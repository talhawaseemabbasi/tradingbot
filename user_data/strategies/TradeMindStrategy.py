"""TradeMind AI - FreqAI LightGBM regression strategy (spot, long-only).

Hypothesis (unproven): a gradient-boosted model on causal 15m/1h/4h features can predict the log
return from the next candle's open to the close 4 candles ahead well enough that predictions above
round-trip costs + margin have positive expectancy after costs. All parameters are hypotheses in
config (trademind.strategy), NOT optimised values.

Run with:  --strategy TradeMindStrategy --freqaimodel TradeMindLGBMRegressor
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any

from freqtrade.strategy import informative
from pandas import DataFrame

from trademind import features as F
from trademind.ft.base_strategy import TradeMindBaseStrategy

TARGET = "&-fwd_ret"


class TradeMindStrategy(TradeMindBaseStrategy):
    ENTRY_TAG = "tm_model"
    startup_candle_count = 250
    plot_config = {
        "main_plot": {"tm_ema200": {"color": "orange"}},
        "subplots": {"prediction": {TARGET: {"color": "blue"}}, "do_predict": {"do_predict": {"color": "brown"}}},
    }

    # ------------------------------------------------------------------ FreqAI features (causal)
    def feature_engineering_expand_all(self, dataframe: DataFrame, period: int, metadata: dict, **kwargs: Any) -> DataFrame:
        """Expanded by FreqAI over indicator_periods_candles x include_timeframes x shifted candles.
        Higher timeframes are merged by FreqAI with merge_informative_pair, which only exposes a
        higher-timeframe candle once it has closed."""
        feats = F.period_features(dataframe, period)
        for col in feats.columns:
            dataframe[f"%-{col}-period"] = feats[col]
        return dataframe

    def feature_engineering_expand_basic(self, dataframe: DataFrame, metadata: dict, **kwargs: Any) -> DataFrame:
        feats = F.basic_features(dataframe)
        for col in feats.columns:
            dataframe[f"%-{col}"] = feats[col]
        return dataframe

    def feature_engineering_standard(self, dataframe: DataFrame, metadata: dict, **kwargs: Any) -> DataFrame:
        dataframe["%-day_of_week"] = dataframe["date"].dt.dayofweek
        dataframe["%-hour_of_day"] = dataframe["date"].dt.hour
        return dataframe

    def set_freqai_targets(self, dataframe: DataFrame, metadata: dict, **kwargs: Any) -> DataFrame:
        horizon = int(self.freqai_info["feature_parameters"]["label_period_candles"])
        dataframe[TARGET] = F.forward_log_return(dataframe, horizon)
        return dataframe

    # ------------------------------------------------------------------ strategy columns
    @informative("1h")
    def populate_indicators_1h(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema50"] = F.ema(dataframe["close"], 50)
        dataframe["ema200"] = F.ema(dataframe["close"], 200)
        return dataframe

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe = self.freqai.start(dataframe, metadata, self)
        return self.add_risk_columns(dataframe)

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        cond = (
            (dataframe["do_predict"] == 1)
            & (dataframe[TARGET] > self.entry_threshold())
            & (dataframe["volume"] > 0)
            & dataframe["tm_vol_ok"]
            & dataframe["tm_stop_frac"].notna()
            & self.trend_ok(dataframe)
        )
        dataframe.loc[cond, ["enter_long", "enter_tag"]] = (1, self.ENTRY_TAG)
        self.record_signal(dataframe, metadata["pair"], TARGET)
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        # Signal invalidated: a valid prediction now expects a return below the exit threshold.
        cond = (dataframe["do_predict"] == 1) & (dataframe[TARGET] < float(self.tm_params["exit_threshold"]))
        dataframe.loc[cond, ["exit_long", "exit_tag"]] = (1, "signal_invalidated")
        return dataframe

    # ------------------------------------------------------------------ model validity
    def model_validity(self, pair: str, row: Any, now: datetime) -> tuple[bool, str]:
        dp = row.get("do_predict")
        if dp is None or int(dp) != 1:
            return False, f"do_predict={dp}"
        pred = row.get(TARGET)
        if pred is None or not math.isfinite(float(pred)):
            return False, "prediction_not_finite"
        if not self._is_backtest():
            ts = self._trained_ts(pair)
            if ts is None:
                return False, "no_trained_model"
            age_h = (now.timestamp() - ts) / 3600
            if age_h > self.risk_cfg.max_model_age_hours:
                return False, f"model_stale:{age_h:.1f}h"
        return True, ""

    def _trained_ts(self, pair: str) -> int | None:
        try:
            ts = self.freqai.dd.pair_dict.get(pair, {}).get("trained_timestamp")
            return int(ts) if ts else None
        except Exception:
            return None

    def _model_ts(self, pair: str) -> str | None:
        ts = self._trained_ts(pair)
        return datetime.fromtimestamp(ts, UTC).isoformat() if ts else None
