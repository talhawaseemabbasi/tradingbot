"""Market regime labelling for reporting (not used as a trading signal).

Each UTC day is labelled from a reference asset's daily closes using only trailing data:
* high_vol: trailing 30-day annualised realised vol >= ``high_vol_threshold``
* otherwise bull / bear / sideways from the trailing 30-day return vs +/- ``trend_threshold``.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd


def label_regimes(
    daily_close: pd.Series, lookback_days: int = 30, trend_threshold: float = 0.10,
    high_vol_threshold: float = 0.80,
) -> pd.Series:
    ret = daily_close / daily_close.shift(lookback_days) - 1.0
    vol = np.log(daily_close).diff().rolling(lookback_days).std() * math.sqrt(365)
    labels = pd.Series("unknown", index=daily_close.index, dtype=object)
    labels[ret >= trend_threshold] = "bull"
    labels[ret <= -trend_threshold] = "bear"
    labels[(ret > -trend_threshold) & (ret < trend_threshold)] = "sideways"
    labels[vol >= high_vol_threshold] = "high_vol"
    return labels


def regime_of_trades(trades: pd.DataFrame, regimes: pd.Series) -> pd.Series:
    """Regime at each trade's entry day (the regime label uses data up to that day's close; it is
    descriptive, for grouping results only)."""
    days = pd.to_datetime(trades["open_date"]).dt.floor("D")
    return days.map(regimes).fillna("unknown")
