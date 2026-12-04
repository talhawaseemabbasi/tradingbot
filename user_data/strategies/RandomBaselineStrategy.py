"""Seeded random-entry baseline. Same filters, risk gate and exits as the model strategy; entries are
pseudo-random (deterministic hash of pair + candle time + seed). If the model cannot beat this on
identical dates and capital, its "edge" is indistinguishable from chance plus the shared exits."""

from __future__ import annotations

import zlib
from typing import Any

import numpy as np
import pandas as pd
from freqtrade.strategy import informative
from pandas import DataFrame

from trademind import features as F
from trademind.ft.base_strategy import TradeMindBaseStrategy


def hashed_uniform(dates: Any, pair: str, seed: int) -> np.ndarray:
    secs = ((dates - pd.Timestamp(0, tz="UTC")) // pd.Timedelta(seconds=1)).to_numpy().astype(np.uint64)
    salt = np.uint64(zlib.crc32(f"{pair}|{seed}".encode()))
    x = (secs ^ salt) * np.uint64(0x9E3779B97F4A7C15)
    x ^= x >> np.uint64(31)
    x *= np.uint64(0xBF58476D1CE4E5B9)
    x ^= x >> np.uint64(29)
    return (x >> np.uint64(11)).astype(np.float64) / float(1 << 53)


class RandomBaselineStrategy(TradeMindBaseStrategy):
    ENTRY_TAG = "tm_random"
    startup_candle_count = 250

    @informative("1h")
    def populate_indicators_1h(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema50"] = F.ema(dataframe["close"], 50)
        dataframe["ema200"] = F.ema(dataframe["close"], 200)
        return dataframe

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return self.add_risk_columns(dataframe)

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        tm = self.config.get("trademind", {})
        p = float(tm.get("random_baseline_entry_prob", 0.02))
        seed = int(tm.get("random_baseline_seed", 1))
        u = hashed_uniform(dataframe["date"], metadata["pair"], seed)
        cond = (u < p) & (dataframe["volume"] > 0) & dataframe["tm_vol_ok"] & dataframe["tm_stop_frac"].notna() & self.trend_ok(dataframe)
        dataframe.loc[cond, ["enter_long", "enter_tag"]] = (1, self.ENTRY_TAG)
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return dataframe
