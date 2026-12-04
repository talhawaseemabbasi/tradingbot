"""EMA trend baseline (no ML). Same risk gate, sizing, stops, take-profit and time limit as the
model strategy, so any difference in results is attributable to the entry signal."""

from __future__ import annotations

from typing import Any

from freqtrade.strategy import informative
from pandas import DataFrame

from trademind import features as F
from trademind.ft.base_strategy import TradeMindBaseStrategy


class EmaBaselineStrategy(TradeMindBaseStrategy):
    ENTRY_TAG = "tm_ema"
    startup_candle_count = 250

    @informative("1h")
    def populate_indicators_1h(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema50"] = F.ema(dataframe["close"], 50)
        dataframe["ema200"] = F.ema(dataframe["close"], 200)
        return dataframe

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema20"] = F.ema(dataframe["close"], 20)
        dataframe["ema50"] = F.ema(dataframe["close"], 50)
        return self.add_risk_columns(dataframe)

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        cross_up = (dataframe["ema20"] > dataframe["ema50"]) & (
            dataframe["ema20"].shift(1) <= dataframe["ema50"].shift(1)
        )
        cond = (
            cross_up
            & (dataframe["volume"] > 0)
            & dataframe["tm_vol_ok"]
            & dataframe["tm_stop_frac"].notna()
            & self.trend_ok(dataframe)
        )
        dataframe.loc[cond, ["enter_long", "enter_tag"]] = (1, self.ENTRY_TAG)
        self.record_signal(dataframe, metadata["pair"], None)
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[dataframe["ema20"] < dataframe["ema50"], ["exit_long", "exit_tag"]] = (1, "ema_cross_down")
        return dataframe

    def model_validity(self, pair: str, row: Any, now: Any) -> tuple[bool, str]:
        return True, "no_model"
