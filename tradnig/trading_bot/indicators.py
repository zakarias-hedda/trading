"""
Technical Indicators Library
============================
A collection of technical indicators for trading strategies.
All functions work with pandas Series/DataFrames.
"""

import pandas as pd
import numpy as np
from typing import Tuple, Optional

from config import (
    SMA_FAST_PERIOD,
    SMA_SLOW_PERIOD,
    EMA_FAST_PERIOD,
    EMA_SLOW_PERIOD,
    RSI_PERIOD,
    RSI_OVERSOLD,
    RSI_OVERBOUGHT,
    MACD_FAST,
    MACD_SLOW,
    MACD_SIGNAL,
    BB_PERIOD,
    BB_STD_DEV,
    ATR_PERIOD,
    STOCH_K_PERIOD,
    STOCH_D_PERIOD,
    STOCH_OVERSOLD,
    STOCH_OVERBOUGHT
)


# =============================================================================
# Moving Averages
# =============================================================================

def sma(series: pd.Series, period: int) -> pd.Series:
    """
    Simple Moving Average.

    Args:
        series: Price series (typically close prices)
        period: Number of periods

    Returns:
        SMA series
    """
    return series.rolling(window=period).mean()


def ema(series: pd.Series, period: int) -> pd.Series:
    """
    Exponential Moving Average.

    Args:
        series: Price series
        period: Number of periods

    Returns:
        EMA series
    """
    return series.ewm(span=period, adjust=False).mean()


def wma(series: pd.Series, period: int) -> pd.Series:
    """
    Weighted Moving Average.

    Args:
        series: Price series
        period: Number of periods

    Returns:
        WMA series
    """
    weights = np.arange(1, period + 1)
    return series.rolling(window=period).apply(
        lambda x: np.dot(x, weights) / weights.sum(), raw=True
    )


def hull_ma(series: pd.Series, period: int) -> pd.Series:
    """
    Hull Moving Average - faster and smoother than SMA.

    Args:
        series: Price series
        period: Number of periods

    Returns:
        HMA series
    """
    half_period = int(period / 2)
    sqrt_period = int(np.sqrt(period))

    wma_half = wma(series, half_period)
    wma_full = wma(series, period)

    return wma(2 * wma_half - wma_full, sqrt_period)


# =============================================================================
# Momentum Indicators
# =============================================================================

def rsi(series: pd.Series, period: int = RSI_PERIOD) -> pd.Series:
    """
    Relative Strength Index.

    Args:
        series: Price series (typically close prices)
        period: RSI period (default 14)

    Returns:
        RSI series (0-100)
    """
    delta = series.diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()

    rs = gain / loss
    return 100 - (100 / (1 + rs))


def stochastic(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    k_period: int = STOCH_K_PERIOD,
    d_period: int = STOCH_D_PERIOD
) -> Tuple[pd.Series, pd.Series]:
    """
    Stochastic Oscillator.

    Args:
        high: High price series
        low: Low price series
        close: Close price series
        k_period: %K period
        d_period: %D period (SMA of %K)

    Returns:
        Tuple of (%K, %D) series
    """
    lowest_low = low.rolling(window=k_period).min()
    highest_high = high.rolling(window=k_period).max()

    k = 100 * ((close - lowest_low) / (highest_high - lowest_low))
    d = k.rolling(window=d_period).mean()

    return k, d


def cci(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    period: int = 20
) -> pd.Series:
    """
    Commodity Channel Index.

    Args:
        high: High price series
        low: Low price series
        close: Close price series
        period: CCI period

    Returns:
        CCI series
    """
    typical_price = (high + low + close) / 3
    sma_tp = typical_price.rolling(window=period).mean()
    mad = typical_price.rolling(window=period).apply(
        lambda x: np.mean(np.abs(x - np.mean(x))), raw=True
    )

    return (typical_price - sma_tp) / (0.015 * mad)


def williams_r(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    period: int = 14
) -> pd.Series:
    """
    Williams %R.

    Args:
        high: High price series
        low: Low price series
        close: Close price series
        period: Look-back period

    Returns:
        Williams %R series (-100 to 0)
    """
    highest_high = high.rolling(window=period).max()
    lowest_low = low.rolling(window=period).min()

    return -100 * ((highest_high - close) / (highest_high - lowest_low))


def momentum(series: pd.Series, period: int = 10) -> pd.Series:
    """
    Price Momentum.

    Args:
        series: Price series
        period: Look-back period

    Returns:
        Momentum series
    """
    return series.diff(period)


def rate_of_change(series: pd.Series, period: int = 10) -> pd.Series:
    """
    Rate of Change (ROC).

    Args:
        series: Price series
        period: Look-back period

    Returns:
        ROC series (percentage)
    """
    return ((series - series.shift(period)) / series.shift(period)) * 100


# =============================================================================
# Trend Indicators
# =============================================================================

def macd(
    series: pd.Series,
    fast: int = MACD_FAST,
    slow: int = MACD_SLOW,
    signal: int = MACD_SIGNAL
) -> Tuple[pd.Series, pd.Series, pd.Series]:
    """
    Moving Average Convergence Divergence.

    Args:
        series: Price series
        fast: Fast EMA period (default 12)
        slow: Slow EMA period (default 26)
        signal: Signal line period (default 9)

    Returns:
        Tuple of (MACD line, Signal line, Histogram)
    """
    ema_fast = ema(series, fast)
    ema_slow = ema(series, slow)

    macd_line = ema_fast - ema_slow
    signal_line = ema(macd_line, signal)
    histogram = macd_line - signal_line

    return macd_line, signal_line, histogram


def adx(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    period: int = 14
) -> Tuple[pd.Series, pd.Series, pd.Series]:
    """
    Average Directional Index.

    Args:
        high: High price series
        low: Low price series
        close: Close price series
        period: ADX period

    Returns:
        Tuple of (ADX, +DI, -DI)
    """
    tr1 = high - low
    tr2 = abs(high - close.shift())
    tr3 = abs(low - close.shift())
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)

    plus_dm = high.diff()
    minus_dm = -low.diff()

    plus_dm = plus_dm.where((plus_dm > minus_dm) & (plus_dm > 0), 0)
    minus_dm = minus_dm.where((minus_dm > plus_dm) & (minus_dm > 0), 0)

    atr = ema(tr, period)
    plus_di = 100 * ema(plus_dm, period) / atr
    minus_di = 100 * ema(minus_dm, period) / atr

    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
    adx_val = ema(dx, period)

    return adx_val, plus_di, minus_di


def supertrend(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    period: int = 10,
    multiplier: float = 3.0
) -> Tuple[pd.Series, pd.Series]:
    """
    SuperTrend indicator.

    Args:
        high: High price series
        low: Low price series
        close: Close price series
        period: ATR period
        multiplier: ATR multiplier

    Returns:
        Tuple of (SuperTrend, Direction) where Direction is 1 for uptrend, -1 for downtrend
    """
    atr_val = atr(high, low, close, period)
    hl2 = (high + low) / 2

    upper_band = hl2 + (multiplier * atr_val)
    lower_band = hl2 - (multiplier * atr_val)

    supertrend = pd.Series(index=close.index, dtype=float)
    direction = pd.Series(index=close.index, dtype=int)

    supertrend.iloc[0] = upper_band.iloc[0]
    direction.iloc[0] = 1

    for i in range(1, len(close)):
        if close.iloc[i] > supertrend.iloc[i-1]:
            supertrend.iloc[i] = lower_band.iloc[i]
            direction.iloc[i] = 1
        else:
            supertrend.iloc[i] = upper_band.iloc[i]
            direction.iloc[i] = -1

        # Adjust bands
        if direction.iloc[i] == 1 and lower_band.iloc[i] < supertrend.iloc[i-1]:
            supertrend.iloc[i] = supertrend.iloc[i-1]
        if direction.iloc[i] == -1 and upper_band.iloc[i] > supertrend.iloc[i-1]:
            supertrend.iloc[i] = supertrend.iloc[i-1]

    return supertrend, direction


# =============================================================================
# Volatility Indicators
# =============================================================================

def bollinger_bands(
    series: pd.Series,
    period: int = BB_PERIOD,
    std_dev: float = BB_STD_DEV
) -> Tuple[pd.Series, pd.Series, pd.Series]:
    """
    Bollinger Bands.

    Args:
        series: Price series
        period: SMA period (default 20)
        std_dev: Standard deviation multiplier (default 2)

    Returns:
        Tuple of (Upper band, Middle band, Lower band)
    """
    middle = sma(series, period)
    std = series.rolling(window=period).std()

    upper = middle + (std_dev * std)
    lower = middle - (std_dev * std)

    return upper, middle, lower


def bollinger_bandwidth(
    series: pd.Series,
    period: int = BB_PERIOD,
    std_dev: float = BB_STD_DEV
) -> pd.Series:
    """
    Bollinger Bandwidth - measures volatility.

    Returns:
        Bandwidth series (percentage)
    """
    upper, middle, lower = bollinger_bands(series, period, std_dev)
    return ((upper - lower) / middle) * 100


def atr(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    period: int = ATR_PERIOD
) -> pd.Series:
    """
    Average True Range.

    Args:
        high: High price series
        low: Low price series
        close: Close price series
        period: ATR period (default 14)

    Returns:
        ATR series
    """
    tr1 = high - low
    tr2 = abs(high - close.shift())
    tr3 = abs(low - close.shift())

    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    return tr.rolling(window=period).mean()


def keltner_channels(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    period: int = 20,
    multiplier: float = 2.0
) -> Tuple[pd.Series, pd.Series, pd.Series]:
    """
    Keltner Channels.

    Args:
        high: High price series
        low: Low price series
        close: Close price series
        period: EMA period
        multiplier: ATR multiplier

    Returns:
        Tuple of (Upper channel, Middle line, Lower channel)
    """
    middle = ema(close, period)
    atr_val = atr(high, low, close, period)

    upper = middle + (multiplier * atr_val)
    lower = middle - (multiplier * atr_val)

    return upper, middle, lower


# =============================================================================
# Volume Indicators
# =============================================================================

def vwap(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    volume: pd.Series
) -> pd.Series:
    """
    Volume Weighted Average Price.
    Note: VWAP is typically reset daily in intraday trading.

    Args:
        high: High price series
        low: Low price series
        close: Close price series
        volume: Volume series

    Returns:
        VWAP series
    """
    typical_price = (high + low + close) / 3
    cumulative_tp_volume = (typical_price * volume).cumsum()
    cumulative_volume = volume.cumsum()

    return cumulative_tp_volume / cumulative_volume


def obv(close: pd.Series, volume: pd.Series) -> pd.Series:
    """
    On-Balance Volume.

    Args:
        close: Close price series
        volume: Volume series

    Returns:
        OBV series
    """
    direction = np.where(close > close.shift(), 1, np.where(close < close.shift(), -1, 0))
    return (volume * direction).cumsum()


def mfi(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    volume: pd.Series,
    period: int = 14
) -> pd.Series:
    """
    Money Flow Index - volume-weighted RSI.

    Args:
        high: High price series
        low: Low price series
        close: Close price series
        volume: Volume series
        period: MFI period

    Returns:
        MFI series (0-100)
    """
    typical_price = (high + low + close) / 3
    raw_money_flow = typical_price * volume

    positive_flow = pd.Series(0.0, index=close.index)
    negative_flow = pd.Series(0.0, index=close.index)

    positive_flow[typical_price > typical_price.shift()] = raw_money_flow
    negative_flow[typical_price < typical_price.shift()] = raw_money_flow

    positive_mf = positive_flow.rolling(window=period).sum()
    negative_mf = negative_flow.rolling(window=period).sum()

    money_ratio = positive_mf / negative_mf
    return 100 - (100 / (1 + money_ratio))


def volume_sma(volume: pd.Series, period: int = 20) -> pd.Series:
    """
    Volume Simple Moving Average.

    Args:
        volume: Volume series
        period: SMA period

    Returns:
        Volume SMA series
    """
    return sma(volume, period)


# =============================================================================
# Signal Generators
# =============================================================================

def sma_crossover_signal(
    df: pd.DataFrame,
    fast_period: int = SMA_FAST_PERIOD,
    slow_period: int = SMA_SLOW_PERIOD
) -> pd.Series:
    """
    SMA Crossover Signal.

    Args:
        df: DataFrame with 'close' column
        fast_period: Fast SMA period
        slow_period: Slow SMA period

    Returns:
        Signal series: 1 (buy), -1 (sell), 0 (hold)
    """
    fast_sma = sma(df['close'], fast_period)
    slow_sma = sma(df['close'], slow_period)

    signal = pd.Series(0, index=df.index)

    # Buy when fast crosses above slow
    signal[(fast_sma > slow_sma) & (fast_sma.shift() <= slow_sma.shift())] = 1
    # Sell when fast crosses below slow
    signal[(fast_sma < slow_sma) & (fast_sma.shift() >= slow_sma.shift())] = -1

    return signal


def rsi_signal(
    df: pd.DataFrame,
    period: int = RSI_PERIOD,
    oversold: int = RSI_OVERSOLD,
    overbought: int = RSI_OVERBOUGHT
) -> pd.Series:
    """
    RSI Signal.

    Args:
        df: DataFrame with 'close' column
        period: RSI period
        oversold: Oversold threshold
        overbought: Overbought threshold

    Returns:
        Signal series: 1 (buy), -1 (sell), 0 (hold)
    """
    rsi_val = rsi(df['close'], period)
    signal = pd.Series(0, index=df.index)

    # Buy when RSI crosses above oversold
    signal[(rsi_val > oversold) & (rsi_val.shift() <= oversold)] = 1
    # Sell when RSI crosses below overbought
    signal[(rsi_val < overbought) & (rsi_val.shift() >= overbought)] = -1

    return signal


def macd_signal(df: pd.DataFrame) -> pd.Series:
    """
    MACD Signal.

    Args:
        df: DataFrame with 'close' column

    Returns:
        Signal series: 1 (buy), -1 (sell), 0 (hold)
    """
    macd_line, signal_line, histogram = macd(df['close'])
    signal = pd.Series(0, index=df.index)

    # Buy when MACD crosses above signal
    signal[(macd_line > signal_line) & (macd_line.shift() <= signal_line.shift())] = 1
    # Sell when MACD crosses below signal
    signal[(macd_line < signal_line) & (macd_line.shift() >= signal_line.shift())] = -1

    return signal


def bollinger_signal(df: pd.DataFrame) -> pd.Series:
    """
    Bollinger Bands Signal - Mean reversion strategy.

    Args:
        df: DataFrame with 'close' column

    Returns:
        Signal series: 1 (buy), -1 (sell), 0 (hold)
    """
    upper, middle, lower = bollinger_bands(df['close'])
    signal = pd.Series(0, index=df.index)

    # Buy when price crosses above lower band
    signal[(df['close'] > lower) & (df['close'].shift() <= lower.shift())] = 1
    # Sell when price crosses below upper band
    signal[(df['close'] < upper) & (df['close'].shift() >= upper.shift())] = -1

    return signal


def stochastic_signal(
    df: pd.DataFrame,
    oversold: int = STOCH_OVERSOLD,
    overbought: int = STOCH_OVERBOUGHT
) -> pd.Series:
    """
    Stochastic Oscillator Signal.

    Args:
        df: DataFrame with 'high', 'low', 'close' columns
        oversold: Oversold threshold
        overbought: Overbought threshold

    Returns:
        Signal series: 1 (buy), -1 (sell), 0 (hold)
    """
    k, d = stochastic(df['high'], df['low'], df['close'])
    signal = pd.Series(0, index=df.index)

    # Buy when %K crosses above %D in oversold zone
    signal[(k > d) & (k.shift() <= d.shift()) & (k < oversold)] = 1
    # Sell when %K crosses below %D in overbought zone
    signal[(k < d) & (k.shift() >= d.shift()) & (k > overbought)] = -1

    return signal


def combined_signal(
    df: pd.DataFrame,
    indicators: list = ['sma', 'rsi', 'macd'],
    threshold: int = 2
) -> pd.Series:
    """
    Combined signal from multiple indicators.

    Args:
        df: DataFrame with OHLCV data
        indicators: List of indicator names to combine
        threshold: Number of agreeing signals required

    Returns:
        Signal series: 1 (buy), -1 (sell), 0 (hold)
    """
    signals = pd.DataFrame(index=df.index)

    if 'sma' in indicators:
        signals['sma'] = sma_crossover_signal(df)
    if 'rsi' in indicators:
        signals['rsi'] = rsi_signal(df)
    if 'macd' in indicators:
        signals['macd'] = macd_signal(df)
    if 'bollinger' in indicators:
        signals['bollinger'] = bollinger_signal(df)
    if 'stochastic' in indicators:
        signals['stochastic'] = stochastic_signal(df)

    # Sum signals
    total = signals.sum(axis=1)

    # Generate final signal based on threshold
    final_signal = pd.Series(0, index=df.index)
    final_signal[total >= threshold] = 1
    final_signal[total <= -threshold] = -1

    return final_signal


# =============================================================================
# Utility Functions
# =============================================================================

def add_all_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """
    Add all common indicators to a DataFrame.

    Args:
        df: DataFrame with OHLCV columns (open, high, low, close, volume)

    Returns:
        DataFrame with added indicator columns
    """
    result = df.copy()

    # Moving averages
    result['sma_9'] = sma(df['close'], 9)
    result['sma_21'] = sma(df['close'], 21)
    result['ema_12'] = ema(df['close'], 12)
    result['ema_26'] = ema(df['close'], 26)

    # Momentum
    result['rsi'] = rsi(df['close'])
    result['stoch_k'], result['stoch_d'] = stochastic(df['high'], df['low'], df['close'])

    # Trend
    macd_line, signal_line, histogram = macd(df['close'])
    result['macd'] = macd_line
    result['macd_signal'] = signal_line
    result['macd_hist'] = histogram

    # Volatility
    result['atr'] = atr(df['high'], df['low'], df['close'])
    upper, middle, lower = bollinger_bands(df['close'])
    result['bb_upper'] = upper
    result['bb_middle'] = middle
    result['bb_lower'] = lower

    # Volume
    result['vwap'] = vwap(df['high'], df['low'], df['close'], df['volume'])
    result['obv'] = obv(df['close'], df['volume'])
    result['volume_sma'] = volume_sma(df['volume'])

    return result


if __name__ == "__main__":
    # Test the indicators
    print("Testing Technical Indicators")
    print("=" * 50)

    # Create sample data
    np.random.seed(42)
    dates = pd.date_range('2024-01-01', periods=100, freq='h')
    close = pd.Series(100 + np.cumsum(np.random.randn(100) * 0.5), index=dates)
    high = close + np.abs(np.random.randn(100) * 0.3)
    low = close - np.abs(np.random.randn(100) * 0.3)
    volume = pd.Series(np.random.randint(1000, 10000, 100), index=dates)

    df = pd.DataFrame({
        'open': close.shift().fillna(close.iloc[0]),
        'high': high,
        'low': low,
        'close': close,
        'volume': volume
    })

    # Test indicators
    print(f"\nLatest close: ${df['close'].iloc[-1]:.2f}")
    print(f"SMA(9): ${sma(df['close'], 9).iloc[-1]:.2f}")
    print(f"EMA(12): ${ema(df['close'], 12).iloc[-1]:.2f}")
    print(f"RSI(14): {rsi(df['close']).iloc[-1]:.1f}")

    macd_line, signal_line, hist = macd(df['close'])
    print(f"MACD: {macd_line.iloc[-1]:.4f}")

    upper, middle, lower = bollinger_bands(df['close'])
    print(f"Bollinger Bands: ${lower.iloc[-1]:.2f} - ${upper.iloc[-1]:.2f}")

    print(f"ATR(14): ${atr(df['high'], df['low'], df['close']).iloc[-1]:.2f}")

    # Test signals
    print("\nSignals:")
    print(f"SMA Crossover: {sma_crossover_signal(df).iloc[-1]}")
    print(f"RSI Signal: {rsi_signal(df).iloc[-1]}")
    print(f"MACD Signal: {macd_signal(df).iloc[-1]}")

    # Test add all indicators
    df_with_indicators = add_all_indicators(df)
    print(f"\nDataFrame columns after adding indicators: {len(df_with_indicators.columns)}")

    print("\nTest complete!")
