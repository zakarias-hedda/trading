"""
Finnhub Connection Test Script
==============================
Tests connection to Finnhub API and demonstrates basic functionality.
"""

import time
from datetime import datetime

from config import FINNHUB_API_KEY, WATCHLIST
from finnhub_data import FinnhubDataProvider, CandleAggregator


def test_quote():
    """Test getting a stock quote."""
    print("\n" + "=" * 50)
    print("TEST: Get Quote")
    print("=" * 50)

    provider = FinnhubDataProvider()
    quote = provider.get_quote("AAPL")

    if quote and quote.get('current', 0) > 0:
        print(f"  Symbol: AAPL")
        print(f"  Current Price: ${quote['current']:.2f}")
        print(f"  Change: ${quote['change']:.2f} ({quote['change_percent']:.2f}%)")
        print(f"  Day High: ${quote['high']:.2f}")
        print(f"  Day Low: ${quote['low']:.2f}")
        print("  Result: PASS")
        return True
    else:
        print("  Result: FAIL - Could not get quote")
        print("  Check your API key in config.py")
        return False


def test_candles():
    """Test getting historical candles."""
    print("\n" + "=" * 50)
    print("TEST: Historical Candles")
    print("=" * 50)

    provider = FinnhubDataProvider()
    df = provider.get_candles("AAPL", resolution="5", days_back=2)

    if not df.empty:
        print(f"  Symbol: AAPL (5-min candles, 2 days)")
        print(f"  Candles received: {len(df)}")
        print(f"  Date range: {df.index[0]} to {df.index[-1]}")
        print(f"  Latest close: ${df['close'].iloc[-1]:.2f}")
        print(f"  Latest volume: {df['volume'].iloc[-1]:,}")
        print("  Result: PASS")
        return True
    else:
        print("  Result: FAIL - No candle data received")
        print("  This might be normal if market is closed")
        return False


def test_multiple_quotes():
    """Test getting quotes for multiple symbols."""
    print("\n" + "=" * 50)
    print("TEST: Multiple Quotes")
    print("=" * 50)

    provider = FinnhubDataProvider()
    quotes = provider.get_quotes(WATCHLIST[:3])  # Test first 3 symbols

    success = True
    for symbol, quote in quotes.items():
        if quote and quote.get('current', 0) > 0:
            print(f"  {symbol}: ${quote['current']:.2f} ({quote['change_percent']:+.2f}%)")
        else:
            print(f"  {symbol}: FAILED")
            success = False

    print(f"  Result: {'PASS' if success else 'PARTIAL'}")
    return success


def test_market_status():
    """Test getting market status."""
    print("\n" + "=" * 50)
    print("TEST: Market Status")
    print("=" * 50)

    provider = FinnhubDataProvider()
    status = provider.get_market_status()

    if status:
        print(f"  Exchange: {status.get('exchange', 'N/A')}")
        print(f"  Is Open: {status.get('isOpen', 'N/A')}")
        print(f"  Session: {status.get('session', 'N/A')}")
        print("  Result: PASS")
        return True
    else:
        print("  Result: FAIL - Could not get market status")
        return False


def test_company_profile():
    """Test getting company profile."""
    print("\n" + "=" * 50)
    print("TEST: Company Profile")
    print("=" * 50)

    provider = FinnhubDataProvider()
    profile = provider.get_company_profile("AAPL")

    if profile:
        print(f"  Name: {profile.get('name', 'N/A')}")
        print(f"  Industry: {profile.get('finnhubIndustry', 'N/A')}")
        print(f"  Market Cap: ${profile.get('marketCapitalization', 0):,.0f}M")
        print(f"  Country: {profile.get('country', 'N/A')}")
        print("  Result: PASS")
        return True
    else:
        print("  Result: FAIL - Could not get company profile")
        return False


def test_websocket(duration: int = 10):
    """Test WebSocket connection (requires market hours)."""
    print("\n" + "=" * 50)
    print(f"TEST: WebSocket Real-time Data ({duration}s)")
    print("=" * 50)

    provider = FinnhubDataProvider()
    received_ticks = []

    def on_tick(tick):
        received_ticks.append(tick)
        if len(received_ticks) <= 5:  # Only print first 5
            print(f"  Tick: {tick['symbol']} ${tick['price']:.2f} vol={tick['volume']}")

    print("  Connecting to WebSocket...")
    provider.start_realtime(["AAPL"], callback=on_tick)

    # Wait for ticks
    print(f"  Listening for {duration} seconds...")
    time.sleep(duration)

    provider.stop_realtime()

    if received_ticks:
        print(f"  Received {len(received_ticks)} ticks")
        print("  Result: PASS")
        return True
    else:
        print("  No ticks received (market might be closed)")
        print("  Result: SKIPPED")
        return None


def test_candle_aggregator():
    """Test the candle aggregator."""
    print("\n" + "=" * 50)
    print("TEST: Candle Aggregator")
    print("=" * 50)

    aggregator = CandleAggregator(interval_seconds=5)  # 5-second candles for testing

    # Simulate ticks
    base_time = int(datetime.now().timestamp() * 1000)
    test_ticks = [
        {'symbol': 'AAPL', 'price': 150.00, 'volume': 100, 'timestamp': base_time},
        {'symbol': 'AAPL', 'price': 150.50, 'volume': 200, 'timestamp': base_time + 1000},
        {'symbol': 'AAPL', 'price': 150.25, 'volume': 150, 'timestamp': base_time + 2000},
        {'symbol': 'AAPL', 'price': 151.00, 'volume': 300, 'timestamp': base_time + 6000},  # New candle
        {'symbol': 'AAPL', 'price': 150.75, 'volume': 100, 'timestamp': base_time + 7000},
    ]

    for tick in test_ticks:
        aggregator.add_tick(tick)

    current = aggregator.get_current_candle('AAPL')
    completed = aggregator.get_completed_candles('AAPL')

    if current:
        print(f"  Current candle: O={current['open']:.2f} H={current['high']:.2f} L={current['low']:.2f} C={current['close']:.2f}")
        print(f"  Completed candles: {len(completed)}")
        print("  Result: PASS")
        return True
    else:
        print("  Result: FAIL")
        return False


def main():
    """Run all tests."""
    print("""
    ╔═══════════════════════════════════════════════════════════╗
    ║           FINNHUB CONNECTION TEST                         ║
    ║                                                           ║
    ║   Testing Finnhub API connectivity and functionality      ║
    ╚═══════════════════════════════════════════════════════════╝
    """)

    # Check API key
    if FINNHUB_API_KEY == "d5a12bhr01qu56mvg6ggd5a12bhr01qu56mvg6h0":
        print("ERROR: Please set your Finnhub API key in config.py")
        print("Get your free API key at: https://finnhub.io/")
        return

    results = {}

    # Run tests
    results['Quote'] = test_quote()
    results['Candles'] = test_candles()
    results['Multiple Quotes'] = test_multiple_quotes()
    results['Market Status'] = test_market_status()
    results['Company Profile'] = test_company_profile()
    results['Candle Aggregator'] = test_candle_aggregator()

    # WebSocket test (optional - only during market hours)
    print("\nRun WebSocket test? (requires market hours, 10 seconds)")
    response = input("Enter 'y' to test or any other key to skip: ")
    if response.lower() == 'y':
        results['WebSocket'] = test_websocket(10)

    # Summary
    print("\n" + "=" * 50)
    print("TEST SUMMARY")
    print("=" * 50)

    passed = sum(1 for r in results.values() if r is True)
    failed = sum(1 for r in results.values() if r is False)
    skipped = sum(1 for r in results.values() if r is None)

    for test_name, result in results.items():
        status = "PASS" if result is True else ("FAIL" if result is False else "SKIP")
        print(f"  {test_name}: {status}")

    print(f"\nTotal: {passed} passed, {failed} failed, {skipped} skipped")

    if failed == 0:
        print("\nAll tests passed! Finnhub integration is working correctly.")
    else:
        print("\nSome tests failed. Check your API key and network connection.")


if __name__ == "__main__":
    main()
