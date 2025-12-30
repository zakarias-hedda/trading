# Trading Bot Project Context

## Overview
Building an **intraday stock trading bot** that uses:
- **Finnhub** for market data (free tier)
- **Interactive Brokers (IB Gateway)** for order execution
- **Python** as the programming language

---

## Current Setup

### IB Gateway
- ✅ Installed and running
- ✅ Logged into paper trading account
- ✅ API enabled in settings
- **Port:** 4002 (paper), 4001 (live)
- **Account:** ~10.9M SEK paper trading balance
- ✅ Successfully executed test trade (bought 1 AAPL @ $272.49)

### Finnhub
- ✅ Account created
- API key needed in `config.py`
- **Free tier limits:** 60 REST calls/min, real-time WebSocket for US stocks

### Python Environment
- Using virtual environment (`venv`)
- IB API installed via: `pip install .` from `IBJts/source/pythonclient/`
- Located at: `~/Desktop/tradnig/`

---

## Project Structure

```
trading_bot/
├── config.py          # API keys, IB settings, risk parameters
├── finnhub_data.py    # Market data provider (REST + WebSocket)
├── ib_executor.py     # Order execution and position management
├── indicators.py      # Technical indicators library
├── trading_bot.py     # Main bot combining everything
├── test_finnhub.py    # Finnhub connection test script
└── requirements.txt   # Dependencies
```

---

## Key Files Summary

### config.py
```python
FINNHUB_API_KEY = "YOUR_KEY"
IB_HOST = "127.0.0.1"
IB_PORT = 4002  # Paper trading
IB_CLIENT_ID = 1
WATCHLIST = ["AAPL", "MSFT", "GOOGL", "TSLA", "NVDA"]
MAX_POSITION_SIZE = 100
STOP_LOSS_PERCENT = 0.02
TAKE_PROFIT_PERCENT = 0.04
```

### finnhub_data.py
Provides:
- `get_quote(symbol)` — Current price
- `get_candles(symbol, resolution, days_back)` — Historical OHLCV
- `start_realtime(symbols, callback)` — WebSocket streaming
- `CandleAggregator` — Build custom timeframe candles from ticks

### ib_executor.py
Provides:
- `connect_and_run(host, port, client_id)`
- `buy_market(symbol, quantity)`
- `sell_market(symbol, quantity)`
- `buy_limit(symbol, quantity, price)`
- `sell_limit(symbol, quantity, price)`
- `buy_stop(symbol, quantity, stop_price)`
- `sell_stop(symbol, quantity, stop_price)` — For stop losses
- `cancel_order_by_id(order_id)`
- `cancel_all_orders()`
- `get_position(symbol)`
- `get_all_positions()`
- `request_account_summary()`

### indicators.py
Available indicators:
- `sma(series, period)` — Simple Moving Average
- `ema(series, period)` — Exponential Moving Average
- `rsi(series, period)` — Relative Strength Index
- `macd(series)` — MACD line, signal, histogram
- `bollinger_bands(series)` — Upper, middle, lower bands
- `atr(high, low, close, period)` — Average True Range
- `vwap(high, low, close, volume)` — Volume Weighted Average Price
- `stochastic(high, low, close)` — %K and %D

Signal generators:
- `sma_crossover_signal(df)`
- `rsi_signal(df)`
- `macd_signal(df)`
- `bollinger_signal(df)`

---

## IB TWS API Reference

### Connection
```python
app.connect("127.0.0.1", 4002, clientId=1)  # Paper trading
app.run()  # Start in thread
app.disconnect()
```

### Ports
| Platform | Port |
|----------|------|
| IB Gateway Paper | 4002 |
| IB Gateway Live | 4001 |
| TWS Paper | 7497 |
| TWS Live | 7496 |

### Key EWrapper Callbacks
```python
def nextValidId(self, orderId):           # Connection confirmed
def error(self, reqId, errorTime, errorCode, errorString, advancedOrderRejectJson=""):
def orderStatus(self, orderId, status, filled, remaining, avgFillPrice, ...):
def execDetails(self, reqId, contract, execution):
def position(self, account, contract, pos, avgCost):
def tickPrice(self, reqId, tickType, price, attrib):  # Live data
def historicalData(self, reqId, bar):                  # Historical bars
```

### Contract Definition
```python
contract = Contract()
contract.symbol = "AAPL"
contract.secType = "STK"
contract.exchange = "SMART"
contract.currency = "USD"
```

### Order Types
```python
order.orderType = "MKT"      # Market
order.orderType = "LMT"      # Limit (set order.lmtPrice)
order.orderType = "STP"      # Stop (set order.auxPrice)
order.orderType = "STP LMT"  # Stop Limit
order.orderType = "TRAIL"    # Trailing Stop
```

---

## Finnhub API Reference

### REST API
```python
import finnhub
client = finnhub.Client(api_key="YOUR_KEY")

# Current quote
quote = client.quote("AAPL")  # Returns: c, h, l, o, pc, t

# Historical candles
candles = client.stock_candles("AAPL", "5", start_timestamp, end_timestamp)
# Resolution: 1, 5, 15, 30, 60, D, W, M
```

### WebSocket (Real-time)
```python
import websocket
ws = websocket.WebSocketApp(
    f"wss://ws.finnhub.io?token={API_KEY}",
    on_message=on_message,
    on_open=on_open
)
# Subscribe: ws.send('{"type":"subscribe","symbol":"AAPL"}')
# Message format: {"type":"trade","data":[{"s":"AAPL","p":150.00,"v":100,"t":1234567890000}]}
```

---

## Data Flow Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                      TRADING BOT                             │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│   ┌──────────────┐    ┌──────────────┐    ┌──────────────┐ │
│   │   Finnhub    │───▶│  Indicators  │───▶│   Strategy   │ │
│   │ (Market Data)│    │ (SMA,RSI,etc)│    │  (Signals)   │ │
│   └──────────────┘    └──────────────┘    └──────┬───────┘ │
│                                                   │         │
│                                                   ▼         │
│                                           ┌──────────────┐ │
│                                           │ IB Executor  │ │
│                                           │  (Orders)    │ │
│                                           └──────────────┘ │
└─────────────────────────────────────────────────────────────┘
```

---

## Next Steps

1. **Add Finnhub API key** to `config.py`
2. **Test Finnhub connection** with `python test_finnhub.py`
3. **Choose a strategy** to implement:
   - Scalping (tick-based, fast execution)
   - Momentum (breakouts, trend following)
   - Mean reversion (RSI oversold/overbought)
   - Moving average crossovers
4. **Customize `calculate_signals()`** in `trading_bot.py`
5. **Paper trade** extensively before going live

---

## Known Issues / Notes

- IB API `error()` callback has 6 parameters in latest version (includes `errorTime`)
- Error codes 2104, 2106, 2107, 2158 are info messages, not errors
- Error 10089 = Need market data subscription (use Finnhub instead)
- Error 300 = Trying to cancel non-existent request (harmless)
- Finnhub WebSocket only provides real-time data during market hours
- Use `reqMarketDataType(3)` for delayed IB data if no subscription

---

## Dependencies

```
finnhub-python>=2.4.19
websocket-client>=1.6.0
pandas>=2.0.0
numpy>=1.24.0
ibapi (install from TWS API download)
```

---

## Useful Commands

```bash
# Activate virtual environment
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Test Finnhub
python test_finnhub.py

# Run trading bot
python trading_bot.py

# Run IB executor test
python ib_executor.py
```

---

## Resources

- [IB TWS API Documentation](https://www.interactivebrokers.com/campus/ibkr-api-page/twsapi-doc/)
- [IB Python Course](https://www.interactivebrokers.com/campus/trading-course/python-tws-api/)
- [Finnhub API Docs](https://finnhub.io/docs/api)
- [Finnhub Python GitHub](https://github.com/Finnhub-Stock-API/finnhub-python)
