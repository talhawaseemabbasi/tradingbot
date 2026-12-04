"""Causal technical features and the regression label.

Every feature at row ``t`` depends only on rows ``<= t`` (verified by tests that append/perturb
future rows). Indicators use recursive/rolling formulas that never look ahead; ``shift`` is only
ever applied with a positive lag for features. The label is the only forward-looking quantity and
is consumed exclusively as a training target.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def ema(series: pd.Series, period: int) -> pd.Series:
    out = series.ewm(span=period, adjust=False, min_periods=period).mean()
    return out


def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    out = 100.0 - 100.0 / (1.0 + rs)
    # All-gain windows: RSI = 100.
    out = out.where(~((avg_loss == 0) & (avg_gain > 0)), 100.0)
    return out


def true_range(df: pd.DataFrame) -> pd.Series:
    prev_close = df["close"].shift(1)
    return pd.concat(
        [df["high"] - df["low"], (df["high"] - prev_close).abs(), (df["low"] - prev_close).abs()],
        axis=1,
    ).max(axis=1)


def atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    return true_range(df).ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    line = ema(close, fast) - ema(close, slow)
    sig = line.ewm(span=signal, adjust=False, min_periods=signal).mean()
    return pd.DataFrame({"macd": line, "macdsignal": sig, "macdhist": line - sig})


def bollinger(close: pd.Series, period: int = 20, n_std: float = 2.0) -> pd.DataFrame:
    mid = close.rolling(period, min_periods=period).mean()
    std = close.rolling(period, min_periods=period).std(ddof=0)
    upper = mid + n_std * std
    lower = mid - n_std * std
    width = (upper - lower) / mid
    pos = (close - lower) / (upper - lower).replace(0.0, np.nan)
    return pd.DataFrame({"bb_mid": mid, "bb_upper": upper, "bb_lower": lower, "bb_width": width, "bb_pos": pos})


def log_return(close: pd.Series, lag: int = 1) -> pd.Series:
    return np.log(close / close.shift(lag))


def realized_vol(close: pd.Series, period: int) -> pd.Series:
    return log_return(close).rolling(period, min_periods=period).std(ddof=0)


def relative_volume(volume: pd.Series, period: int) -> pd.Series:
    return volume / volume.rolling(period, min_periods=period).mean().replace(0.0, np.nan)


def period_features(df: pd.DataFrame, period: int) -> pd.DataFrame:
    """Scale-free features for one lookback period (FreqAI expands these over timeframes/shifts)."""
    close = df["close"]
    bb = bollinger(close, period)
    return pd.DataFrame(
        {
            "rsi": rsi(close, period),
            "ret": log_return(close, period),
            "vol": realized_vol(close, period),
            "atr_pct": atr(df, period) / close,
            "ema_dist": close / ema(close, period) - 1.0,
            "bb_width": bb["bb_width"],
            "bb_pos": bb["bb_pos"],
            "rel_volume": relative_volume(df["volume"], period),
        },
        index=df.index,
    )


def basic_features(df: pd.DataFrame) -> pd.DataFrame:
    close = df["close"]
    e20, e50, e200 = ema(close, 20), ema(close, 50), ema(close, 200)
    m = macd(close)
    return pd.DataFrame(
        {
            "ret1": log_return(close, 1),
            "ret4": log_return(close, 4),
            "hl_range": (df["high"] - df["low"]) / close,
            "body": (close - df["open"]) / close,
            "ema20_50": e20 / e50 - 1.0,
            "ema50_200": e50 / e200 - 1.0,
            "close_ema200": close / e200 - 1.0,
            "macd": m["macd"] / close,
            "macdsignal": m["macdsignal"] / close,
            "macdhist": m["macdhist"] / close,
            "log_volume": np.log1p(df["volume"]),
        },
        index=df.index,
    )


def forward_log_return(df: pd.DataFrame, horizon: int) -> pd.Series:
    """Training label: log return from the NEXT candle's open (earliest executable price after a
    signal on the close of candle t) to the close of candle t+horizon. The last ``horizon`` rows are
    NaN because their outcome is unknown; they are never used for training."""
    if horizon < 1:
        raise ValueError("horizon must be >= 1")
    entry = df["open"].shift(-1)
    exit_ = df["close"].shift(-horizon)
    return np.log(exit_ / entry)
