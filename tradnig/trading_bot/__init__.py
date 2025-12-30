"""
Trading Bot Package
===================
Intraday stock trading bot using Finnhub for data and Interactive Brokers for execution.
"""

from .config import *
from .finnhub_data import FinnhubDataProvider, CandleAggregator, get_quote, get_candles
from .ib_executor import IBExecutor, connect_and_run, buy_market, sell_market
from .indicators import sma, ema, rsi, macd, bollinger_bands, atr, vwap
from .trading_bot import TradingBot, Signal, Trade

__version__ = "1.0.0"
__author__ = "Trading Bot"
