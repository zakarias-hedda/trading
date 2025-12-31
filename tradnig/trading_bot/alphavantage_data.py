"""
Alpha Vantage Market Data Provider
==================================
Provides market data via REST API with polling-based real-time updates.
"""

import requests
import threading
import time
from datetime import datetime, timedelta
from collections import defaultdict
from typing import Callable, Dict, List, Optional
import pandas as pd

from config import (
    ALPHAVANTAGE_API_KEY,
    ALPHAVANTAGE_RATE_LIMIT,
    ALPHAVANTAGE_RATE_WINDOW,
    DEFAULT_CANDLE_INTERVAL,
    CANDLE_HISTORY_DAYS,
    TICK_BUFFER_SIZE
)


BASE_URL = "https://www.alphavantage.co/query"

# Map our interval format to Alpha Vantage format
INTERVAL_MAP = {
    "1": "1min",
    "5": "5min",
    "15": "15min",
    "30": "30min",
    "60": "60min",
    "D": "daily",
    "W": "weekly",
    "M": "monthly"
}


class RateLimiter:
    """Simple rate limiter for API calls."""

    def __init__(self, max_calls: int = ALPHAVANTAGE_RATE_LIMIT, window: int = ALPHAVANTAGE_RATE_WINDOW):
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
                    print(f"Rate limit reached, waiting {sleep_time:.1f}s...")
                    time.sleep(sleep_time)
                self.calls = self.calls[1:]

            self.calls.append(time.time())


class AlphaVantageDataProvider:
    """
    Market data provider using Alpha Vantage REST API.

    Usage:
        provider = AlphaVantageDataProvider()

        # Get current quote
        quote = provider.get_quote("AAPL")

        # Get historical candles
        df = provider.get_candles("AAPL", resolution="5", days_back=5)

        # Start polling-based real-time updates
        provider.start_realtime(["AAPL", "MSFT"], callback=my_callback)
    """

    def __init__(self, api_key: str = ALPHAVANTAGE_API_KEY):
        self.api_key = api_key
        self.rate_limiter = RateLimiter()

        # Polling state (Alpha Vantage doesn't have WebSocket)
        self.polling_thread: Optional[threading.Thread] = None
        self.polling_running = False
        self.polling_symbols: List[str] = []
        self.polling_callbacks: List[Callable] = []
        self.polling_interval = 15  # Seconds between polls (respect rate limits)

        # Tick storage
        self.ticks: Dict[str, List[dict]] = defaultdict(list)
        self.tick_lock = threading.Lock()

        # Cache for quotes to reduce API calls
        self.quote_cache: Dict[str, dict] = {}
        self.cache_ttl = 10  # Cache TTL in seconds

    # =========================================================================
    # REST API Methods
    # =========================================================================

    def get_quote(self, symbol: str) -> dict:
        """
        Get current quote for a symbol.

        Returns:
            dict with keys: symbol, current, high, low, open, previous_close,
                           volume, timestamp, change, change_percent
        """
        self.rate_limiter.wait_if_needed()
        try:
            params = {
                "function": "GLOBAL_QUOTE",
                "symbol": symbol,
                "apikey": self.api_key
            }
            response = requests.get(BASE_URL, params=params)
            data = response.json()

            if "Global Quote" not in data or not data["Global Quote"]:
                print(f"No quote data for {symbol}: {data.get('Note', data.get('Information', 'Unknown error'))}")
                return {}

            quote = data["Global Quote"]

            current = float(quote.get("05. price", 0))
            previous_close = float(quote.get("08. previous close", 0))
            change = float(quote.get("09. change", 0))
            change_percent_str = quote.get("10. change percent", "0%").replace("%", "")
            change_percent = float(change_percent_str) if change_percent_str else 0

            return {
                'symbol': symbol,
                'current': current,
                'high': float(quote.get("03. high", 0)),
                'low': float(quote.get("04. low", 0)),
                'open': float(quote.get("02. open", 0)),
                'previous_close': previous_close,
                'volume': int(quote.get("06. volume", 0)),
                'timestamp': quote.get("07. latest trading day", ""),
                'change': change,
                'change_percent': change_percent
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
            DataFrame with columns: open, high, low, close, volume (indexed by timestamp)
        """
        self.rate_limiter.wait_if_needed()

        # Map resolution to Alpha Vantage format
        av_interval = INTERVAL_MAP.get(resolution, "5min")

        try:
            if resolution in ["D", "W", "M"]:
                # Use daily/weekly/monthly endpoints
                if resolution == "D":
                    function = "TIME_SERIES_DAILY"
                elif resolution == "W":
                    function = "TIME_SERIES_WEEKLY"
                else:
                    function = "TIME_SERIES_MONTHLY"

                params = {
                    "function": function,
                    "symbol": symbol,
                    "outputsize": "full" if days_back > 100 else "compact",
                    "apikey": self.api_key
                }
            else:
                # Use intraday endpoint
                params = {
                    "function": "TIME_SERIES_INTRADAY",
                    "symbol": symbol,
                    "interval": av_interval,
                    "outputsize": "full",  # Get extended history
                    "apikey": self.api_key
                }

            response = requests.get(BASE_URL, params=params)
            data = response.json()

            # Find the time series key
            time_series_key = None
            for key in data.keys():
                if "Time Series" in key:
                    time_series_key = key
                    break

            if not time_series_key:
                print(f"No candle data for {symbol}: {data.get('Note', data.get('Information', 'Unknown error'))}")
                return pd.DataFrame()

            time_series = data[time_series_key]

            # Parse data into DataFrame
            rows = []
            for timestamp_str, values in time_series.items():
                rows.append({
                    'timestamp': pd.to_datetime(timestamp_str),
                    'open': float(values["1. open"]),
                    'high': float(values["2. high"]),
                    'low': float(values["3. low"]),
                    'close': float(values["4. close"]),
                    'volume': int(values["5. volume"])
                })

            if not rows:
                return pd.DataFrame()

            df = pd.DataFrame(rows)
            df.set_index('timestamp', inplace=True)
            df.sort_index(inplace=True)

            # Filter to requested days
            cutoff = datetime.now() - timedelta(days=days_back)
            df = df[df.index >= cutoff]

            return df

        except Exception as e:
            print(f"Error getting candles for {symbol}: {e}")
            return pd.DataFrame()

    def get_company_profile(self, symbol: str) -> dict:
        """Get company overview information."""
        self.rate_limiter.wait_if_needed()
        try:
            params = {
                "function": "OVERVIEW",
                "symbol": symbol,
                "apikey": self.api_key
            }
            response = requests.get(BASE_URL, params=params)
            data = response.json()

            if not data or "Symbol" not in data:
                print(f"No company data for {symbol}")
                return {}

            return {
                'name': data.get('Name', ''),
                'description': data.get('Description', ''),
                'exchange': data.get('Exchange', ''),
                'industry': data.get('Industry', ''),
                'sector': data.get('Sector', ''),
                'marketCapitalization': float(data.get('MarketCapitalization', 0)),
                'country': data.get('Country', ''),
                'peRatio': float(data.get('PERatio', 0)) if data.get('PERatio') != 'None' else 0,
                '52WeekHigh': float(data.get('52WeekHigh', 0)),
                '52WeekLow': float(data.get('52WeekLow', 0))
            }
        except Exception as e:
            print(f"Error getting company profile for {symbol}: {e}")
            return {}

    def get_market_status(self) -> dict:
        """
        Get current market status.
        Note: Alpha Vantage doesn't have a dedicated market status endpoint.
        This returns a basic status based on current time.
        """
        now = datetime.now()
        eastern_offset = -5  # EST (simplified, doesn't account for DST)

        # Convert to Eastern time (simplified)
        eastern_hour = (now.hour + eastern_offset) % 24

        is_weekday = now.weekday() < 5
        is_market_hours = 9 <= eastern_hour < 16  # 9:30 AM - 4:00 PM simplified

        is_open = is_weekday and is_market_hours

        return {
            'exchange': 'US',
            'isOpen': is_open,
            'session': 'regular' if is_open else 'closed',
            'timestamp': now.isoformat()
        }

    # =========================================================================
    # Polling-based Real-time Methods
    # =========================================================================

    def start_realtime(
        self,
        symbols: List[str],
        callback: Optional[Callable[[dict], None]] = None
    ):
        """
        Start polling-based real-time updates for symbols.

        Note: Alpha Vantage doesn't provide WebSocket streaming.
        This uses periodic polling instead.

        Args:
            symbols: List of symbols to monitor
            callback: Function called with each update: callback({'symbol': 'AAPL', 'price': 150.0, 'volume': 100, 'timestamp': 1234567890})
        """
        if self.polling_running:
            print("Polling already running. Stop it first.")
            return

        self.polling_symbols = symbols
        if callback:
            self.polling_callbacks.append(callback)

        self.polling_running = True
        self.polling_thread = threading.Thread(target=self._polling_loop, daemon=True)
        self.polling_thread.start()
        print(f"Polling-based updates started for {symbols}")
        print(f"  Note: Alpha Vantage uses polling (every {self.polling_interval}s), not real-time WebSocket")

    def _polling_loop(self):
        """Main polling loop for fetching quotes."""
        while self.polling_running:
            for symbol in self.polling_symbols:
                if not self.polling_running:
                    break

                try:
                    quote = self.get_quote(symbol)
                    if quote and quote.get('current', 0) > 0:
                        tick = {
                            'symbol': symbol,
                            'price': quote['current'],
                            'volume': quote.get('volume', 0),
                            'timestamp': int(time.time() * 1000)  # Milliseconds
                        }

                        # Store tick
                        with self.tick_lock:
                            self.ticks[symbol].append(tick)
                            if len(self.ticks[symbol]) > TICK_BUFFER_SIZE:
                                self.ticks[symbol] = self.ticks[symbol][-TICK_BUFFER_SIZE:]

                        # Call callbacks
                        for cb in self.polling_callbacks:
                            try:
                                cb(tick)
                            except Exception as e:
                                print(f"Callback error: {e}")

                except Exception as e:
                    print(f"Polling error for {symbol}: {e}")

            # Wait before next poll cycle
            time.sleep(self.polling_interval)

    def stop_realtime(self):
        """Stop polling updates."""
        self.polling_running = False
        print("Polling updates stopped")

    def subscribe(self, symbol: str):
        """Add symbol to polling list."""
        if symbol not in self.polling_symbols:
            self.polling_symbols.append(symbol)
            print(f"Added {symbol} to polling")

    def unsubscribe(self, symbol: str):
        """Remove symbol from polling list."""
        if symbol in self.polling_symbols:
            self.polling_symbols.remove(symbol)
            print(f"Removed {symbol} from polling")

    def add_callback(self, callback: Callable[[dict], None]):
        """Add a callback for real-time data."""
        self.polling_callbacks.append(callback)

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
_provider: Optional[AlphaVantageDataProvider] = None

def get_provider() -> AlphaVantageDataProvider:
    """Get or create the singleton data provider."""
    global _provider
    if _provider is None:
        _provider = AlphaVantageDataProvider()
    return _provider


# Convenience functions
def get_quote(symbol: str) -> dict:
    """Get current quote for a symbol."""
    return get_provider().get_quote(symbol)

def get_candles(symbol: str, resolution: str = "5", days_back: int = 5) -> pd.DataFrame:
    """Get historical candles for a symbol."""
    return get_provider().get_candles(symbol, resolution, days_back)

def start_realtime(symbols: List[str], callback: Optional[Callable] = None):
    """Start real-time polling."""
    get_provider().start_realtime(symbols, callback)

def stop_realtime():
    """Stop real-time polling."""
    get_provider().stop_realtime()


if __name__ == "__main__":
    # Test the data provider
    print("Testing Alpha Vantage Data Provider")
    print("=" * 50)

    provider = AlphaVantageDataProvider()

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
