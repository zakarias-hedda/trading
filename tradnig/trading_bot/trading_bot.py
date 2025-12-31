"""
Trading Bot - Main Orchestrator
===============================
Combines market data, indicators, and order execution into a complete trading system.
"""

import time
import threading
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Callable
from dataclasses import dataclass, field
from enum import Enum
import pytz
import pandas as pd

from config import (
    WATCHLIST,
    MAX_POSITION_SIZE,
    MAX_POSITION_VALUE,
    MAX_TOTAL_POSITIONS,
    MAX_PORTFOLIO_RISK,
    STOP_LOSS_PERCENT,
    TAKE_PROFIT_PERCENT,
    MARKET_OPEN_HOUR,
    MARKET_OPEN_MINUTE,
    MARKET_CLOSE_HOUR,
    MARKET_CLOSE_MINUTE,
    PAPER_TRADING,
    LOG_TRADES,
    LOG_SIGNALS,
    DEFAULT_CANDLE_INTERVAL,
    CANDLE_HISTORY_DAYS
)

from alphavantage_data import AlphaVantageDataProvider, CandleAggregator
from ib_executor import IBExecutor, Position
from indicators import (
    add_all_indicators,
    sma_crossover_signal,
    rsi_signal,
    macd_signal,
    bollinger_signal,
    combined_signal,
    rsi,
    sma,
    atr
)


class Signal(Enum):
    """Trading signal types."""
    BUY = 1
    SELL = -1
    HOLD = 0


@dataclass
class TradeSetup:
    """Represents a potential trade setup."""
    symbol: str
    signal: Signal
    price: float
    quantity: int
    stop_loss: float
    take_profit: float
    confidence: float = 0.0
    reason: str = ""
    timestamp: datetime = field(default_factory=datetime.now)


@dataclass
class Trade:
    """Represents an executed trade."""
    symbol: str
    action: str  # BUY or SELL
    quantity: int
    price: float
    order_id: int
    stop_order_id: Optional[int] = None
    tp_order_id: Optional[int] = None
    timestamp: datetime = field(default_factory=datetime.now)
    pnl: float = 0.0
    closed: bool = False


class TradingBot:
    """
    Main trading bot that orchestrates data, signals, and execution.

    Usage:
        bot = TradingBot()
        bot.start()

        # To stop:
        bot.stop()

    The bot will:
    1. Connect to IB Gateway and Finnhub
    2. Monitor watchlist symbols
    3. Generate trading signals
    4. Execute trades with risk management
    5. Manage positions (stop loss, take profit)
    """

    def __init__(
        self,
        watchlist: List[str] = WATCHLIST,
        strategy: str = "combined"
    ):
        self.watchlist = watchlist
        self.strategy = strategy

        # Components
        self.data_provider: Optional[AlphaVantageDataProvider] = None
        self.executor: Optional[IBExecutor] = None
        self.candle_aggregator: Optional[CandleAggregator] = None

        # State
        self.running = False
        self.market_open = False
        self.quotes: Dict[str, dict] = {}
        self.candles: Dict[str, pd.DataFrame] = {}
        self.signals: Dict[str, Signal] = {}
        self.trades: List[Trade] = []
        self.active_trades: Dict[str, Trade] = {}

        # Threads
        self.main_thread: Optional[threading.Thread] = None
        self.monitor_thread: Optional[threading.Thread] = None

        # Timezone for market hours
        self.eastern = pytz.timezone('US/Eastern')

        # Callbacks
        self.on_signal: Optional[Callable] = None
        self.on_trade: Optional[Callable] = None

    # =========================================================================
    # Initialization
    # =========================================================================

    def _init_components(self) -> bool:
        """Initialize all components."""
        print("Initializing trading bot components...")

        # Initialize data provider
        print("  Connecting to Alpha Vantage...")
        self.data_provider = AlphaVantageDataProvider()

        # Initialize executor
        print("  Connecting to IB Gateway...")
        self.executor = IBExecutor()
        if not self.executor.connect_and_run():
            print("  Failed to connect to IB Gateway!")
            return False

        # Initialize candle aggregator for real-time data
        self.candle_aggregator = CandleAggregator(interval_seconds=60)

        # Set up executor callbacks
        self.executor.on_order_status = self._on_order_status
        self.executor.on_execution = self._on_execution

        print("  All components initialized successfully")
        return True

    def _load_historical_data(self):
        """Load historical candle data for all watchlist symbols."""
        print(f"Loading historical data for {len(self.watchlist)} symbols...")

        for symbol in self.watchlist:
            df = self.data_provider.get_candles(
                symbol,
                resolution=DEFAULT_CANDLE_INTERVAL,
                days_back=CANDLE_HISTORY_DAYS
            )
            if not df.empty:
                # Add indicators
                self.candles[symbol] = add_all_indicators(df)
                print(f"  {symbol}: {len(df)} candles loaded")
            else:
                print(f"  {symbol}: No data available")
            time.sleep(0.5)  # Rate limiting

    def _start_realtime_data(self):
        """Start real-time data streaming."""
        print("Starting real-time data streaming...")

        def on_tick(tick):
            """Handle incoming ticks."""
            symbol = tick['symbol']
            self.quotes[symbol] = {
                'price': tick['price'],
                'volume': tick['volume'],
                'timestamp': tick['timestamp']
            }
            # Add to candle aggregator
            self.candle_aggregator.add_tick(tick)

        self.data_provider.start_realtime(self.watchlist, callback=on_tick)

    # =========================================================================
    # Market Hours
    # =========================================================================

    def is_market_hours(self) -> bool:
        """Check if market is currently open."""
        now = datetime.now(self.eastern)

        # Check if weekday
        if now.weekday() >= 5:  # Saturday = 5, Sunday = 6
            return False

        # Check time
        market_open = now.replace(
            hour=MARKET_OPEN_HOUR,
            minute=MARKET_OPEN_MINUTE,
            second=0
        )
        market_close = now.replace(
            hour=MARKET_CLOSE_HOUR,
            minute=MARKET_CLOSE_MINUTE,
            second=0
        )

        return market_open <= now <= market_close

    def time_to_market_open(self) -> timedelta:
        """Get time until market opens."""
        now = datetime.now(self.eastern)

        # Next market open
        next_open = now.replace(
            hour=MARKET_OPEN_HOUR,
            minute=MARKET_OPEN_MINUTE,
            second=0
        )

        # If past open time, next open is tomorrow
        if now >= next_open:
            next_open += timedelta(days=1)

        # Skip weekends
        while next_open.weekday() >= 5:
            next_open += timedelta(days=1)

        return next_open - now

    # =========================================================================
    # Signal Generation
    # =========================================================================

    def calculate_signals(self) -> Dict[str, TradeSetup]:
        """
        Calculate trading signals for all symbols.

        Override this method to implement custom strategies.
        """
        setups = {}

        for symbol in self.watchlist:
            if symbol not in self.candles or self.candles[symbol].empty:
                continue

            df = self.candles[symbol]
            setup = self._generate_signal(symbol, df)

            if setup and setup.signal != Signal.HOLD:
                setups[symbol] = setup
                if LOG_SIGNALS:
                    print(f"Signal: {symbol} {setup.signal.name} @ ${setup.price:.2f} ({setup.reason})")

        return setups

    def _generate_signal(self, symbol: str, df: pd.DataFrame) -> Optional[TradeSetup]:
        """Generate signal for a single symbol."""
        if len(df) < 50:  # Need enough data
            return None

        # Get latest price
        current_price = df['close'].iloc[-1]

        # Calculate signal based on strategy
        if self.strategy == "sma_crossover":
            signal_series = sma_crossover_signal(df)
            reason = "SMA Crossover"
        elif self.strategy == "rsi":
            signal_series = rsi_signal(df)
            reason = "RSI"
        elif self.strategy == "macd":
            signal_series = macd_signal(df)
            reason = "MACD"
        elif self.strategy == "bollinger":
            signal_series = bollinger_signal(df)
            reason = "Bollinger Bands"
        elif self.strategy == "combined":
            signal_series = combined_signal(df, indicators=['sma', 'rsi', 'macd'], threshold=2)
            reason = "Combined (2/3)"
        else:
            signal_series = combined_signal(df, indicators=['sma', 'rsi', 'macd'], threshold=2)
            reason = "Combined"

        # Get latest signal
        latest_signal = signal_series.iloc[-1]

        if latest_signal == 0:
            return TradeSetup(
                symbol=symbol,
                signal=Signal.HOLD,
                price=current_price,
                quantity=0,
                stop_loss=0,
                take_profit=0
            )

        # Calculate position size
        quantity = self._calculate_position_size(symbol, current_price)
        if quantity == 0:
            return None

        # Calculate stop loss and take profit
        atr_value = df['atr'].iloc[-1] if 'atr' in df.columns else current_price * 0.02

        if latest_signal == 1:  # BUY
            stop_loss = current_price - (2 * atr_value)
            take_profit = current_price + (3 * atr_value)
            signal = Signal.BUY
        else:  # SELL
            stop_loss = current_price + (2 * atr_value)
            take_profit = current_price - (3 * atr_value)
            signal = Signal.SELL

        # Calculate confidence based on multiple factors
        confidence = self._calculate_confidence(df)

        return TradeSetup(
            symbol=symbol,
            signal=signal,
            price=current_price,
            quantity=quantity,
            stop_loss=stop_loss,
            take_profit=take_profit,
            confidence=confidence,
            reason=reason
        )

    def _calculate_position_size(self, symbol: str, price: float) -> int:
        """Calculate appropriate position size based on risk management."""
        # Check if already have position
        if symbol in self.active_trades:
            return 0

        # Check total positions
        if len(self.active_trades) >= MAX_TOTAL_POSITIONS:
            return 0

        # Calculate based on max position value
        max_shares_by_value = int(MAX_POSITION_VALUE / price)

        # Calculate based on portfolio risk
        portfolio_value = self.executor.get_net_liquidation() or 1000000
        risk_per_trade = portfolio_value * MAX_PORTFOLIO_RISK
        max_shares_by_risk = int(risk_per_trade / (price * STOP_LOSS_PERCENT))

        # Take minimum of all constraints
        quantity = min(MAX_POSITION_SIZE, max_shares_by_value, max_shares_by_risk)

        return max(1, quantity)  # At least 1 share

    def _calculate_confidence(self, df: pd.DataFrame) -> float:
        """Calculate confidence score for a signal (0-1)."""
        confidence = 0.5  # Base confidence

        # RSI confirmation
        rsi_val = df['rsi'].iloc[-1] if 'rsi' in df.columns else 50
        if 30 < rsi_val < 70:
            confidence += 0.1

        # Volume confirmation
        if 'volume' in df.columns and 'volume_sma' in df.columns:
            if df['volume'].iloc[-1] > df['volume_sma'].iloc[-1]:
                confidence += 0.1

        # Trend confirmation (price above/below SMA)
        if 'sma_21' in df.columns:
            if df['close'].iloc[-1] > df['sma_21'].iloc[-1]:
                confidence += 0.1

        # MACD histogram positive/negative
        if 'macd_hist' in df.columns:
            if df['macd_hist'].iloc[-1] > 0:
                confidence += 0.1

        return min(1.0, confidence)

    # =========================================================================
    # Trade Execution
    # =========================================================================

    def execute_trades(self, setups: Dict[str, TradeSetup]):
        """Execute trades based on signals."""
        for symbol, setup in setups.items():
            if setup.confidence < 0.5:
                print(f"Skipping {symbol}: confidence too low ({setup.confidence:.2f})")
                continue

            if setup.signal == Signal.BUY:
                self._execute_buy(setup)
            elif setup.signal == Signal.SELL:
                self._execute_sell(setup)

    def _execute_buy(self, setup: TradeSetup):
        """Execute a buy order with stop loss."""
        if not PAPER_TRADING:
            # Double-check for live trading
            print(f"LIVE TRADING: Would buy {setup.quantity} {setup.symbol}")
            return

        # Place market order
        order_id = self.executor.buy_market(setup.symbol, setup.quantity)

        # Place stop loss order
        stop_order_id = self.executor.sell_stop(
            setup.symbol,
            setup.quantity,
            setup.stop_loss
        )

        # Record trade
        trade = Trade(
            symbol=setup.symbol,
            action="BUY",
            quantity=setup.quantity,
            price=setup.price,
            order_id=order_id,
            stop_order_id=stop_order_id
        )

        self.trades.append(trade)
        self.active_trades[setup.symbol] = trade

        if LOG_TRADES:
            print(f"TRADE: BUY {setup.quantity} {setup.symbol} @ ${setup.price:.2f}")
            print(f"  Stop Loss: ${setup.stop_loss:.2f}")
            print(f"  Take Profit: ${setup.take_profit:.2f}")

        if self.on_trade:
            self.on_trade(trade)

    def _execute_sell(self, setup: TradeSetup):
        """Execute a sell order (close position or short)."""
        # Check if we have a position to close
        if setup.symbol in self.active_trades:
            trade = self.active_trades[setup.symbol]

            # Cancel stop loss order
            if trade.stop_order_id:
                self.executor.cancel_order_by_id(trade.stop_order_id)

            # Sell position
            order_id = self.executor.sell_market(setup.symbol, trade.quantity)

            # Calculate P&L
            trade.pnl = (setup.price - trade.price) * trade.quantity
            trade.closed = True

            del self.active_trades[setup.symbol]

            if LOG_TRADES:
                print(f"TRADE: SELL {trade.quantity} {setup.symbol} @ ${setup.price:.2f}")
                print(f"  P&L: ${trade.pnl:.2f}")

    # =========================================================================
    # Position Management
    # =========================================================================

    def manage_positions(self):
        """Check and manage existing positions (stop loss, take profit)."""
        for symbol, trade in list(self.active_trades.items()):
            if symbol not in self.quotes:
                continue

            current_price = self.quotes[symbol]['price']

            # Check take profit (manual since we only set stop loss orders)
            take_profit = trade.price * (1 + TAKE_PROFIT_PERCENT)

            if current_price >= take_profit:
                print(f"Take profit triggered for {symbol} @ ${current_price:.2f}")

                # Cancel stop loss
                if trade.stop_order_id:
                    self.executor.cancel_order_by_id(trade.stop_order_id)

                # Sell position
                self.executor.sell_market(symbol, trade.quantity)

                trade.pnl = (current_price - trade.price) * trade.quantity
                trade.closed = True
                del self.active_trades[symbol]

    # =========================================================================
    # Callbacks
    # =========================================================================

    def _on_order_status(self, order_id: int, status: str, filled: float, avg_price: float):
        """Handle order status updates from IB."""
        # Find trade with this order
        for symbol, trade in self.active_trades.items():
            if trade.order_id == order_id:
                if status == "Filled":
                    trade.price = avg_price
                    print(f"Order filled: {trade.action} {trade.quantity} {symbol} @ ${avg_price:.2f}")
                break

    def _on_execution(self, exec_info: dict):
        """Handle execution details from IB."""
        pass  # Additional execution handling if needed

    # =========================================================================
    # Main Loop
    # =========================================================================

    def _main_loop(self):
        """Main trading loop."""
        print("\n" + "=" * 60)
        print("Trading bot started")
        print(f"Strategy: {self.strategy}")
        print(f"Watchlist: {', '.join(self.watchlist)}")
        print("=" * 60 + "\n")

        # Load initial historical data
        self._load_historical_data()

        # Start real-time data
        self._start_realtime_data()

        # Main loop
        last_candle_update = time.time()
        candle_update_interval = 60  # Update candles every minute

        while self.running:
            try:
                # Check market hours
                self.market_open = self.is_market_hours()

                if not self.market_open:
                    wait_time = self.time_to_market_open()
                    if wait_time.total_seconds() > 3600:
                        print(f"Market closed. Opens in {wait_time}")
                        time.sleep(60)  # Check every minute
                    else:
                        print(f"Market opens in {wait_time}")
                        time.sleep(min(60, wait_time.total_seconds()))
                    continue

                # Update candles periodically
                if time.time() - last_candle_update > candle_update_interval:
                    self._update_candles()
                    last_candle_update = time.time()

                # Generate signals
                setups = self.calculate_signals()

                # Execute trades
                if setups:
                    self.execute_trades(setups)

                # Manage existing positions
                self.manage_positions()

                # Sleep before next iteration
                time.sleep(5)  # Check every 5 seconds

            except KeyboardInterrupt:
                print("\nReceived interrupt signal...")
                break
            except Exception as e:
                print(f"Error in main loop: {e}")
                time.sleep(10)

        print("Trading bot stopped")

    def _update_candles(self):
        """Update candle data with latest from aggregator."""
        for symbol in self.watchlist:
            # Get completed candles from aggregator
            new_candles = self.candle_aggregator.get_candles_df(symbol)

            if not new_candles.empty and symbol in self.candles:
                # Append new candles
                self.candles[symbol] = pd.concat([
                    self.candles[symbol],
                    new_candles
                ]).drop_duplicates()

                # Re-calculate indicators
                self.candles[symbol] = add_all_indicators(self.candles[symbol])

    # =========================================================================
    # Control Methods
    # =========================================================================

    def start(self):
        """Start the trading bot."""
        if self.running:
            print("Bot is already running")
            return

        # Initialize components
        if not self._init_components():
            print("Failed to initialize components")
            return

        # Start main loop in thread
        self.running = True
        self.main_thread = threading.Thread(target=self._main_loop, daemon=True)
        self.main_thread.start()

    def stop(self):
        """Stop the trading bot."""
        print("Stopping trading bot...")
        self.running = False

        # Stop real-time data
        if self.data_provider:
            self.data_provider.stop_realtime()

        # Cancel all open orders (safety)
        if self.executor:
            # Optionally cancel all orders
            # self.executor.cancel_all_orders()
            self.executor.disconnect_and_stop()

        # Wait for thread
        if self.main_thread:
            self.main_thread.join(timeout=5)

        print("Trading bot stopped")

    def status(self) -> dict:
        """Get current bot status."""
        return {
            'running': self.running,
            'market_open': self.market_open,
            'active_positions': len(self.active_trades),
            'total_trades': len(self.trades),
            'watchlist': self.watchlist,
            'strategy': self.strategy
        }

    def get_pnl(self) -> float:
        """Get total P&L from all trades."""
        return sum(t.pnl for t in self.trades if t.closed)


# =============================================================================
# CLI Interface
# =============================================================================

def main():
    """Run the trading bot."""
    import argparse

    parser = argparse.ArgumentParser(description='Intraday Trading Bot')
    parser.add_argument('--strategy', type=str, default='combined',
                       choices=['sma_crossover', 'rsi', 'macd', 'bollinger', 'combined'],
                       help='Trading strategy to use')
    parser.add_argument('--symbols', type=str, nargs='+', default=WATCHLIST,
                       help='Symbols to trade')
    parser.add_argument('--dry-run', action='store_true',
                       help='Run without executing trades')

    args = parser.parse_args()

    print("""
    ╔═══════════════════════════════════════════════════════════╗
    ║           INTRADAY TRADING BOT v1.0                       ║
    ║                                                           ║
    ║   Press Ctrl+C to stop                                    ║
    ╚═══════════════════════════════════════════════════════════╝
    """)

    if not PAPER_TRADING:
        print("WARNING: Live trading mode enabled!")
        response = input("Are you sure you want to continue? (yes/no): ")
        if response.lower() != 'yes':
            print("Aborted.")
            return

    # Create and start bot
    bot = TradingBot(watchlist=args.symbols, strategy=args.strategy)

    try:
        bot.start()

        # Keep main thread alive
        while bot.running:
            time.sleep(1)

    except KeyboardInterrupt:
        print("\nShutdown requested...")
    finally:
        bot.stop()

    # Print summary
    print("\n" + "=" * 50)
    print("SESSION SUMMARY")
    print("=" * 50)
    print(f"Total trades: {len(bot.trades)}")
    print(f"Total P&L: ${bot.get_pnl():.2f}")


if __name__ == "__main__":
    main()
