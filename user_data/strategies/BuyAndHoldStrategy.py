"""Buy-and-hold benchmark: buys each whitelisted pair once at the first backtest candle with an equal
share of capital and holds to the end (Freqtrade force-exits at the end of the backtest). Same fee
model. This is a benchmark only and deliberately bypasses the TradeMind risk gate - it is never used
for paper or live trading (it refuses to run outside backtesting)."""

from __future__ import annotations

from typing import Any

from freqtrade.enums import RunMode
from freqtrade.strategy import IStrategy
from pandas import DataFrame


class BuyAndHoldStrategy(IStrategy):
    INTERFACE_VERSION = 3
    can_short = False
    timeframe = "15m"
    minimal_roi = {"0": 1000.0}
    stoploss = -0.99
    use_exit_signal = False
    startup_candle_count = 0

    def bot_start(self, **kwargs: Any) -> None:
        if self.dp and self.dp.runmode not in (RunMode.BACKTEST, RunMode.HYPEROPT, RunMode.OTHER):
            raise RuntimeError("BuyAndHoldStrategy is a backtest benchmark only")

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["enter_long"] = 1
        dataframe["enter_tag"] = "buy_and_hold"
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return dataframe
