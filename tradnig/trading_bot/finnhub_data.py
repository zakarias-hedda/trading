"""
Finnhub Market Data Provider
============================
Provides market data via REST API and real-time WebSocket streaming.
"""

import finnhub
import websocket
import json
import threading
import time
from datetime import datetime, timedelta
from collections import defaultdict
from typing import Callable, Dict, List, Optional
import pandas as pd

from config import (
    FINNHUB_API_KEY,
    FINNHUB_RATE_LIMIT,
    FINNHUB_RATE_WINDOW,
    DEFAULT_CANDLE_INTERVAL,
    CANDLE_HISTORY_DAYS,
    TICK_BUFFER_SIZE
)


class RateLimiter:
    """Simple rate limiter for API calls."""

    def __init__(self, max_calls: int = FINNHUB_RATE_LIMIT, window: int = FINNHUB_RATE_WINDOW):
        self.max_calls = max_calls
        self.window = window
        self.calls = []
        self.lock = threading.Lock()

    def wait_if_needed(self):
        """Block if rate limit would be exceeded."""
        with self.lock:
            now = time.time()
            # Remove old calls outside window
            self.calls = [t for t in self.calls if now - t < self.window]

            if len(self.calls) >= self.max_calls:
                # Wait until oldest call expires
                sleep_time = self.window - (now - self.calls[0]) + 0.1
                if sleep_time > 0:
                    time.sleep(sleep_time)
                self.calls = self.calls[1:]

            self.calls.append(time.time())


class FinnhubDataProvider:
    """
    Market data provider using Finnhub REST API and WebSocket.

    Usage:
        provider = FinnhubDataProvider()

        # Get current quote
        quote = provider.get_quote("AAPL")

        # Get historical candles
        df = provider.get_candles("AAPL", resolution="5", days_back=5)

        # Start real-time streaming
        provider.start_realtime(["AAPL", "MSFT"], callback=my_callback)
    """

    def __init__(self, api_key: str = FINNHUB_API_KEY):
        self.api_key = api_key
        self.client = finnhub.Client(api_key=api_key)
        self.rate_limiter = RateLimiter()

        # WebSocket state
        self.ws: Optional[websocket.WebSocketApp] = None
        self.ws_thread: Optional[threading.Thread] = None
        self.ws_running = False
        self.ws_callbacks: List[Callable] = []

        # Tick storage
        self.ticks: Dict[str, List[dict]] = defaultdict(list)
        self.tick_lock = threading.Lock()

    # =========================================================================
    # REST API Methods
    # =========================================================================

    def get_quote(self, symbol: str) -> dict:
        """
        Get current quote for a symbol.

        Returns:
            dict with keys: c (current), h (high), l (low), o (open),
                           pc (previous close), t (timestamp)
        """
        self.rate_limiter.wait_if_needed()
        try:
            quote = self.client.quote(symbol)
            return {
                'symbol': symbol,
                'current': quote.get('c', 0),
                'high': quote.get('h', 0),
                'low': quote.get('l', 0),
                'open': quote.get('o', 0),
                'previous_close': quote.get('pc', 0),
                'timestamp': quote.get('t', 0),
                'change': quote.get('c', 0) - quote.get('pc', 0),
                'change_percent': ((quote.get('c', 0) - quote.get('pc', 0)) / quote.get('pc', 1)) * 100 if quote.get('pc', 0) else 0
            }
        except Exception as e:
            print(f"Error getting quote for {symbol}: {e}")
            return {}

    def get_quotes(self, symbols: List[str]) -> Dict[str, dict]:
        """Get quotes for multiple symbols."""
        quotes = {}
        for symbol in symbols:
            quotes[symbol] = self.get_quote(symbol)
        return quotes

    def get_candles(
        self,
        symbol: str,
        resolution: str = DEFAULT_CANDLE_INTERVAL,
        days_back: int = CANDLE_HISTORY_DAYS
    ) -> pd.DataFrame:
        """
        Get historical OHLCV candles.

        Args:
            symbol: Stock symbol
            resolution: 1, 5, 15, 30, 60, D, W, M
            days_back: Number of days of history

        Returns:
            DataFrame with columns: timestamp, open, high, low, close, volume
        """
        self.rate_limiter.wait_if_needed()

        end_time = int(datetime.now().timestamp())
        start_time = int((datetime.now() - timedelta(days=days_back)).timestamp())

        try:
            candles = self.client.stock_candles(symbol, resolution, start_time, end_time)

            if candles.get('s') != 'ok':
                print(f"No candle data for {symbol}: {candles.get('s')}")
                return pd.DataFrame()

            df = pd.DataFrame({
                'timestamp': pd.to_datetime(candles['t'], unit='s'),
                'open': candles['o'],
                'high': candles['h'],
                'low': candles['l'],
                'close': candles['c'],
                'volume': candles['v']
            })

            df.set_index('timestamp', inplace=True)
            df.sort_index(inplace=True)

            return df

        except Exception as e:
            print(f"Error getting candles for {symbol}: {e}")
            return pd.DataFrame()

    def get_company_profile(self, symbol: str) -> dict:
        """Get company profile information."""
        self.rate_limiter.wait_if_needed()
        try:
            return self.client.company_profile2(symbol=symbol)
        except Exception as e:
            print(f"Error getting company profile for {symbol}: {e}")
            return {}

    def get_market_status(self) -> dict:
        """Get current market status (open/closed)."""
        self.rate_limiter.wait_if_needed()
        try:
            return self.client.market_status(exchange='US')
        except Exception as e:
            print(f"Error getting market status: {e}")
            return {}

    # =========================================================================
    # WebSocket Real-time Methods
    # =========================================================================

    def start_realtime(
        self,
        symbols: List[str],
        callback: Optional[Callable[[dict], None]] = None
    ):
        """
        Start real-time WebSocket streaming for symbols.

        Args:
            symbols: List of symbols to subscribe to
            callback: Function called with each trade: callback({'symbol': 'AAPL', 'price': 150.0, 'volume': 100, 'timestamp': 1234567890})
        """
        if self.ws_running:
            print("WebSocket already running. Stop it first.")
            return

        if callback:
            self.ws_callbacks.append(callback)

        def on_message(ws, message):
            data = json.loads(message)
            if data.get('type') == 'trade':
                for trade in data.get('data', []):
                    tick = {
                        'symbol': trade['s'],
                        'price': trade['p'],
                        'volume': trade['v'],
                        'timestamp': trade['t']
                    }

                    # Store tick
                    with self.tick_lock:
                        self.ticks[tick['symbol']].append(tick)
                        # Limit buffer size
                        if len(self.ticks[tick['symbol']]) > TICK_BUFFER_SIZE:
                            self.ticks[tick['symbol']] = self.ticks[tick['symbol']][-TICK_BUFFER_SIZE:]

                    # Call callbacks
                    for cb in self.ws_callbacks:
                        try:
                            cb(tick)
                        except Exception as e:
                            print(f"Callback error: {e}")

        def on_error(ws, error):
            print(f"WebSocket error: {error}")

        def on_close(ws, close_status_code, close_msg):
            print(f"WebSocket closed: {close_status_code} - {close_msg}")
            self.ws_running = False

        def on_open(ws):
            print("WebSocket connected")
            for symbol in symbols:
                ws.send(json.dumps({'type': 'subscribe', 'symbol': symbol}))
                print(f"  Subscribed to {symbol}")
            self.ws_running = True

        self.ws = websocket.WebSocketApp(
            f"wss://ws.finnhub.io?token={self.api_key}",
            on_message=on_message,
            on_error=on_error,
            on_close=on_close,
            on_open=on_open
        )

        self.ws_thread = threading.Thread(target=self.ws.run_forever, daemon=True)
        self.ws_thread.start()
        print("Real-time streaming started")

    def stop_realtime(self):
        """Stop WebSocket streaming."""
        if self.ws:
            self.ws.close()
            self.ws_running = False
            print("Real-time streaming stopped")

    def subscribe(self, symbol: str):
        """Subscribe to additional symbol on running WebSocket."""
        if self.ws and self.ws_running:
            self.ws.send(json.dumps({'type': 'subscribe', 'symbol': symbol}))
            print(f"Subscribed to {symbol}")

    def unsubscribe(self, symbol: str):
        """Unsubscribe from symbol on running WebSocket."""
        if self.ws and self.ws_running:
            self.ws.send(json.dumps({'type': 'unsubscribe', 'symbol': symbol}))
            print(f"Unsubscribed from {symbol}")

    def add_callback(self, callback: Callable[[dict], None]):
        """Add a callback for real-time data."""
        self.ws_callbacks.append(callback)

    def get_recent_ticks(self, symbol: str, count: int = 100) -> List[dict]:
        """Get recent ticks from buffer."""
        with self.tick_lock:
            return self.ticks.get(symbol, [])[-count:]

    def clear_ticks(self, symbol: Optional[str] = None):
        """Clear tick buffer for symbol or all symbols."""
        with self.tick_lock:
            if symbol:
                self.ticks[symbol] = []
            else:
                self.ticks.clear()


class CandleAggregator:
    """
    Aggregates real-time ticks into candles of custom timeframes.

    Usage:
        aggregator = CandleAggregator(interval_seconds=60)  # 1-minute candles
        aggregator.add_tick({'symbol': 'AAPL', 'price': 150.0, 'volume': 100, 'timestamp': 1234567890000})

        candle = aggregator.get_current_candle('AAPL')
        completed_candles = aggregator.get_completed_candles('AAPL')
    """

    def __init__(self, interval_seconds: int = 60):
        self.interval = interval_seconds * 1000  # Convert to milliseconds
        self.current_candles: Dict[str, dict] = {}
        self.completed_candles: Dict[str, List[dict]] = defaultdict(list)
        self.lock = threading.Lock()

    def add_tick(self, tick: dict):
        """Add a tick and update candles."""
        symbol = tick['symbol']
        price = tick['price']
        volume = tick['volume']
        timestamp = tick['timestamp']  # Milliseconds

        # Calculate candle period start
        period_start = (timestamp // self.interval) * self.interval

        with self.lock:
            if symbol not in self.current_candles:
                # Start new candle
                self.current_candles[symbol] = {
                    'symbol': symbol,
                    'period_start': period_start,
                    'open': price,
                    'high': price,
                    'low': price,
                    'close': price,
                    'volume': volume,
                    'tick_count': 1
                }
            else:
                candle = self.current_candles[symbol]

                if period_start > candle['period_start']:
                    # Complete current candle and start new one
                    self.completed_candles[symbol].append(candle.copy())

                    self.current_candles[symbol] = {
                        'symbol': symbol,
                        'period_start': period_start,
                        'open': price,
                        'high': price,
                        'low': price,
                        'close': price,
                        'volume': volume,
                        'tick_count': 1
                    }
                else:
                    # Update current candle
                    candle['high'] = max(candle['high'], price)
                    candle['low'] = min(candle['low'], price)
                    candle['close'] = price
                    candle['volume'] += volume
                    candle['tick_count'] += 1

    def get_current_candle(self, symbol: str) -> Optional[dict]:
        """Get the current (incomplete) candle for a symbol."""
        with self.lock:
            return self.current_candles.get(symbol)

    def get_completed_candles(self, symbol: str, count: int = 100) -> List[dict]:
        """Get completed candles for a symbol."""
        with self.lock:
            return self.completed_candles.get(symbol, [])[-count:]

    def get_candles_df(self, symbol: str) -> pd.DataFrame:
        """Get completed candles as DataFrame."""
        candles = self.get_completed_candles(symbol)
        if not candles:
            return pd.DataFrame()

        df = pd.DataFrame(candles)
        df['timestamp'] = pd.to_datetime(df['period_start'], unit='ms')
        df.set_index('timestamp', inplace=True)
        return df[['open', 'high', 'low', 'close', 'volume']]


# Singleton instance for easy import
_provider: Optional[FinnhubDataProvider] = None

def get_provider() -> FinnhubDataProvider:
    """Get or create the singleton data provider."""
    global _provider
    if _provider is None:
        _provider = FinnhubDataProvider()
    return _provider


# Convenience functions
def get_quote(symbol: str) -> dict:
    """Get current quote for a symbol."""
    return get_provider().get_quote(symbol)

def get_candles(symbol: str, resolution: str = "5", days_back: int = 5) -> pd.DataFrame:
    """Get historical candles for a symbol."""
    return get_provider().get_candles(symbol, resolution, days_back)

def start_realtime(symbols: List[str], callback: Optional[Callable] = None):
    """Start real-time streaming."""
    get_provider().start_realtime(symbols, callback)

def stop_realtime():
    """Stop real-time streaming."""
    get_provider().stop_realtime()


if __name__ == "__main__":
    # Test the data provider
    print("Testing Finnhub Data Provider")
    print("=" * 50)

    provider = FinnhubDataProvider()

    # Test quote
    print("\nGetting quote for AAPL...")
    quote = provider.get_quote("AAPL")
    if quote:
        print(f"  Current: ${quote['current']:.2f}")
        print(f"  Change: {quote['change_percent']:.2f}%")

    # Test candles
    print("\nGetting 5-minute candles for AAPL (last 2 days)...")
    df = provider.get_candles("AAPL", "5", 2)
    if not df.empty:
        print(f"  Got {len(df)} candles")
        print(f"  Latest: {df.iloc[-1]['close']:.2f}")

    # Test market status
    print("\nChecking market status...")
    status = provider.get_market_status()
    if status:
        print(f"  Exchange: {status.get('exchange', 'N/A')}")
        print(f"  Is Open: {status.get('isOpen', 'N/A')}")

    print("\nTest complete!")
