"""
Trading Bot Configuration
=========================
Central configuration for all API keys, connection settings, and trading parameters.
"""

# =============================================================================
# ALPHA VANTAGE SETTINGS
# =============================================================================
ALPHAVANTAGE_API_KEY = "N6V9JY6PO56ARM8J"  # Get from https://www.alphavantage.co/support/#api-key

# =============================================================================
# INTERACTIVE BROKERS SETTINGS
# =============================================================================
IB_HOST = "127.0.0.1"
IB_PORT = 4002          # 4002 = IB Gateway Paper, 4001 = IB Gateway Live
                        # 7497 = TWS Paper, 7496 = TWS Live
IB_CLIENT_ID = 1        # Unique client ID for this connection

# =============================================================================
# TRADING PARAMETERS
# =============================================================================

# Watchlist - stocks to monitor and trade
WATCHLIST = ["AAPL", "MSFT", "GOOGL", "TSLA", "NVDA"]

# Position sizing
MAX_POSITION_SIZE = 100         # Max shares per position
MAX_POSITION_VALUE = 50000      # Max USD value per position
MAX_TOTAL_POSITIONS = 5         # Max number of concurrent positions
MAX_PORTFOLIO_RISK = 0.02       # Max 2% of portfolio at risk per trade

# Risk management
STOP_LOSS_PERCENT = 0.02        # 2% stop loss
TAKE_PROFIT_PERCENT = 0.04      # 4% take profit (2:1 risk/reward)
TRAILING_STOP_PERCENT = 0.015   # 1.5% trailing stop

# =============================================================================
# TRADING HOURS (US Eastern Time)
# =============================================================================
MARKET_OPEN_HOUR = 9
MARKET_OPEN_MINUTE = 30
MARKET_CLOSE_HOUR = 16
MARKET_CLOSE_MINUTE = 0

# Pre-market and after-hours (if enabled)
EXTENDED_HOURS_ENABLED = False
PRE_MARKET_START_HOUR = 4
AFTER_HOURS_END_HOUR = 20

# =============================================================================
# STRATEGY SETTINGS
# =============================================================================

# SMA Crossover
SMA_FAST_PERIOD = 9
SMA_SLOW_PERIOD = 21

# EMA Settings
EMA_FAST_PERIOD = 12
EMA_SLOW_PERIOD = 26

# RSI Settings
RSI_PERIOD = 14
RSI_OVERSOLD = 30
RSI_OVERBOUGHT = 70

# MACD Settings
MACD_FAST = 12
MACD_SLOW = 26
MACD_SIGNAL = 9

# Bollinger Bands
BB_PERIOD = 20
BB_STD_DEV = 2

# ATR Settings
ATR_PERIOD = 14

# VWAP Settings (reset daily)
VWAP_ENABLED = True

# Stochastic Settings
STOCH_K_PERIOD = 14
STOCH_D_PERIOD = 3
STOCH_OVERSOLD = 20
STOCH_OVERBOUGHT = 80

# =============================================================================
# DATA SETTINGS
# =============================================================================

# Candle aggregation
DEFAULT_CANDLE_INTERVAL = "5"   # 5-minute candles (1, 5, 15, 30, 60, D, W, M)
CANDLE_HISTORY_DAYS = 5         # Days of historical data to fetch

# Real-time data
REALTIME_ENABLED = True
TICK_BUFFER_SIZE = 1000         # Number of ticks to keep in memory

# =============================================================================
# LOGGING AND DEBUG
# =============================================================================
LOG_LEVEL = "INFO"              # DEBUG, INFO, WARNING, ERROR
LOG_TRADES = True               # Log all trade executions
LOG_SIGNALS = True              # Log all trading signals
PAPER_TRADING = True            # Safety flag - set False only for live trading

# =============================================================================
# API RATE LIMITS
# =============================================================================
ALPHAVANTAGE_RATE_LIMIT = 5     # Calls per minute (free tier: 5/min, 500/day)
ALPHAVANTAGE_RATE_WINDOW = 60   # Window in seconds
