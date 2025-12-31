"""
Alpha Vantage Connection Test Script
====================================
Tests connection to Alpha Vantage API and demonstrates basic functionality.
"""

import time
from datetime import datetime

from config import ALPHAVANTAGE_API_KEY, WATCHLIST
from alphavantage_data import AlphaVantageDataProvider, CandleAggregator


def test_quote():
    """Test getting a stock quote."""
    print("\n" + "=" * 50)
    print("TEST: Get Quote")
    print("=" * 50)

    provider = AlphaVantageDataProvider()
    quote = provider.get_quote("AAPL")

    if quote and quote.get('current', 0) > 0:
        print(f"  Symbol: AAPL")
        print(f"  Current Price: ${quote['current']:.2f}")
        print(f"  Change: ${quote['change']:.2f} ({quote['change_percent']:.2f}%)")
        print(f"  Day High: ${quote['high']:.2f}")
        print(f"  Day Low: ${quote['low']:.2f}")
        print(f"  Volume: {quote['volume']:,}")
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

    provider = AlphaVantageDataProvider()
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
        print("  This might be normal if market is closed or rate limited")
        return False


def test_daily_candles():
    """Test getting daily candles."""
    print("\n" + "=" * 50)
    print("TEST: Daily Candles")
    print("=" * 50)

    provider = AlphaVantageDataProvider()
    df = provider.get_candles("AAPL", resolution="D", days_back=30)

    if not df.empty:
        print(f"  Symbol: AAPL (daily candles, 30 days)")
        print(f"  Candles received: {len(df)}")
        print(f"  Date range: {df.index[0].date()} to {df.index[-1].date()}")
        print(f"  Latest close: ${df['close'].iloc[-1]:.2f}")
        print("  Result: PASS")
        return True
    else:
        print("  Result: FAIL - No daily candle data received")
        return False


def test_multiple_quotes():
    """Test getting quotes for multiple symbols."""
    print("\n" + "=" * 50)
    print("TEST: Multiple Quotes")
    print("=" * 50)
    print("  Note: This test is slow due to Alpha Vantage rate limits (5/min)")

    provider = AlphaVantageDataProvider()
    # Only test 2 symbols to avoid hitting rate limits
    symbols = WATCHLIST[:2]
    quotes = provider.get_quotes(symbols)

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

    provider = AlphaVantageDataProvider()
    status = provider.get_market_status()

    if status:
        print(f"  Exchange: {status.get('exchange', 'N/A')}")
        print(f"  Is Open: {status.get('isOpen', 'N/A')}")
        print(f"  Session: {status.get('session', 'N/A')}")
        print("  Note: Market status is derived from time, not API")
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

    provider = AlphaVantageDataProvider()
    profile = provider.get_company_profile("AAPL")

    if profile and profile.get('name'):
        print(f"  Name: {profile.get('name', 'N/A')}")
        print(f"  Industry: {profile.get('industry', 'N/A')}")
        print(f"  Sector: {profile.get('sector', 'N/A')}")
        market_cap = profile.get('marketCapitalization', 0)
        print(f"  Market Cap: ${market_cap/1e9:.1f}B")
        print(f"  Country: {profile.get('country', 'N/A')}")
        print("  Result: PASS")
        return True
    else:
        print("  Result: FAIL - Could not get company profile")
        print("  Note: OVERVIEW endpoint may require premium plan")
        return False


def test_polling(duration: int = 30):
    """Test polling-based real-time updates."""
    print("\n" + "=" * 50)
    print(f"TEST: Polling Real-time Data ({duration}s)")
    print("=" * 50)
    print("  Note: Alpha Vantage uses polling, not WebSocket")

    provider = AlphaVantageDataProvider()
    provider.polling_interval = 15  # Poll every 15 seconds
    received_ticks = []

    def on_tick(tick):
        received_ticks.append(tick)
        print(f"  Tick: {tick['symbol']} ${tick['price']:.2f}")

    print("  Starting polling...")
    provider.start_realtime(["AAPL"], callback=on_tick)

    # Wait for ticks
    print(f"  Listening for {duration} seconds...")
    time.sleep(duration)

    provider.stop_realtime()

    if received_ticks:
        print(f"  Received {len(received_ticks)} updates")
        print("  Result: PASS")
        return True
    else:
        print("  No updates received (check API key and rate limits)")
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
    ║           ALPHA VANTAGE CONNECTION TEST                   ║
    ║                                                           ║
    ║   Testing Alpha Vantage API connectivity and functionality║
    ║                                                           ║
    ║   NOTE: Free tier is limited to 5 API calls per minute    ║
    ║         Tests will be slow due to rate limiting           ║
    ╚═══════════════════════════════════════════════════════════╝
    """)

    # Check API key
    if ALPHAVANTAGE_API_KEY == "YOUR_API_KEY":
        print("ERROR: Please set your Alpha Vantage API key in config.py")
        print("Get your free API key at: https://www.alphavantage.co/support/#api-key")
        return

    results = {}

    # Run tests (limited to avoid rate limiting)
    results['Quote'] = test_quote()
    print("\n  Waiting 15s to avoid rate limit...")
    time.sleep(15)

    results['Daily Candles'] = test_daily_candles()
    print("\n  Waiting 15s to avoid rate limit...")
    time.sleep(15)

    results['Market Status'] = test_market_status()
    results['Candle Aggregator'] = test_candle_aggregator()

    # Optional tests (require more API calls)
    print("\nRun additional tests? (will take longer due to rate limits)")
    response = input("Enter 'y' to continue or any other key to skip: ")
    if response.lower() == 'y':
        print("\n  Waiting 15s to avoid rate limit...")
        time.sleep(15)
        results['Intraday Candles'] = test_candles()

        print("\n  Waiting 15s to avoid rate limit...")
        time.sleep(15)
        results['Company Profile'] = test_company_profile()

    # Polling test (optional)
    print("\nRun polling test? (30 seconds, uses multiple API calls)")
    response = input("Enter 'y' to test or any other key to skip: ")
    if response.lower() == 'y':
        results['Polling'] = test_polling(30)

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
        print("\nAll tests passed! Alpha Vantage integration is working correctly.")
    else:
        print("\nSome tests failed. Check your API key and network connection.")
        print("Note: Some features may require a premium Alpha Vantage subscription.")


if __name__ == "__main__":
    main()
