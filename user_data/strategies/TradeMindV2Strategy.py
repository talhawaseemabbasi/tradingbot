"""TradeMind V2 production strategy: decision engine over APPROVED research strategies (paper by default).

* Approved strategies (config/approved_strategies.json, mode "paper") may open trades - only if their
  research gate status is passing and the approval references the current gate report.
* Shadow strategies (mode "shadow") are evaluated and logged every candle but never trade.
* With no approved strategy the decision is always HOLD ("no validated strategy: remain in cash").
* Every entry still passes the independent TradeMind risk engine (custom_stake_amount + confirm_trade_entry).
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
from freqtrade.persistence import Trade
from pandas import DataFrame

from trademind.decision import decide, load_registry
from trademind.ft.base_strategy import TradeMindBaseStrategy
from trademind.ft.v2_frames import build_frame, merge_onto_base, strategy_columns
from trademind.research.features_v2 import HIGHER_TF, TF_MINUTES, resample_weekly

logger = logging.getLogger(__name__)


def exit_rules(family: str, params: dict[str, Any]) -> tuple[float | None, int]:
    """Take-profit R multiple and max hold (bars) per family - must equal strategies_v2.signals (tested)."""
    tp = {"B_mean_reversion": 2.0}.get(family, params.get("tp_r"))
    hold = {"A_trend": 100, "B_mean_reversion": 24, "C_breakout": 100, "E_pullback": 48}.get(family)
    return (float(tp) if tp else None), int(hold if hold is not None else params.get("roc_n", 100))


class TradeMindV2Strategy(TradeMindBaseStrategy):
    ENTRY_TAG = "v2:none"
    timeframe = "15m"
    startup_candle_count = 600  # per timeframe: 1d strategies need a 50-week EMA on the weekly HTF

    def bot_start(self, **kwargs: Any) -> None:
        super().bot_start(**kwargs)
        tm = self.tm_cfg
        reg = Path(tm.get("strategy_registry", "config/approved_strategies.json"))
        gates = Path(tm.get("research_gates", "reports/research_v2/gates.json"))
        self.v2_approved, p1 = load_registry(reg, gates, "paper")
        self.v2_shadow, p2 = load_registry(reg, gates, "shadow")
        for p in p1 + p2:
            self.risk._event(datetime.now(UTC), "warning", "strategy_registry", p)
        self.v2_specs = {s.id: s for s in [*self.v2_approved, *self.v2_shadow]}
        self.v2_last_decision: dict[str, str] = {}
        logger.info("V2 decision engine: %d approved (paper), %d shadow strategies", len(self.v2_approved), len(self.v2_shadow))

    def bot_loop_start(self, current_time: datetime, **kwargs: Any) -> None:
        super().bot_loop_start(current_time, **kwargs)
        if self._is_backtest():
            return
        # Degradation monitor (scheduler) may SUSPEND approved strategies; it can never add or loosen one.
        try:
            p = self.tm_state_dir / "strategy_status.json"
            status = json.loads(p.read_text()) if p.exists() else {}
            suspended = {k for k, v in status.items() if v.get("state") == "suspended"}
            before = {s.id for s in self.v2_approved}
            self.v2_approved = [s for s in self.v2_approved if s.id not in suspended]
            for sid in before - {s.id for s in self.v2_approved}:
                self.risk._event(current_time, "warning", "strategy_suspended", f"{sid} suspended by degradation monitor")
        except Exception:
            logger.exception("could not read strategy status; keeping approved list unchanged")

    # ------------------------------------------------------------------ data
    def _tfs(self) -> set[str]:
        tfs = {"4h", "1d"}
        for s in getattr(self, "v2_specs", {}).values():
            tfs |= {s.tf, HIGHER_TF[s.tf]}
        tfs.discard("1w")
        tfs.discard(self.timeframe)
        return tfs

    def informative_pairs(self) -> list[tuple[str, str]]:
        pairs = list(dict.fromkeys([*self.dp.current_whitelist(), "BTC/USDT"])) if self.dp else []
        return [(p, tf) for p in pairs for tf in sorted(self._tfs())]

    def _raw(self, pair: str, tf: str, base: DataFrame, pair_now: str) -> DataFrame:
        if tf == "1w":
            return resample_weekly(self._raw(pair, "1d", base, pair_now))
        if tf == self.timeframe and pair == pair_now:
            return base[["date", "open", "high", "low", "close", "volume"]]
        df = self.dp.get_pair_dataframe(pair, tf)
        return df[["date", "open", "high", "low", "close", "volume"]].reset_index(drop=True)

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        pair = metadata["pair"]
        dataframe = self.add_risk_columns(dataframe)
        dataframe["v2_regime"] = "unknown"
        frames: dict[str, DataFrame] = {}
        for sid, spec in self.v2_specs.items():
            try:
                tf = spec.tf
                if tf not in frames:
                    frames[tf] = build_frame(tf, self._raw(pair, tf, dataframe, pair),
                                             self._raw(pair, HIGHER_TF[tf], dataframe, pair),
                                             self._raw("BTC/USDT", tf, dataframe, pair),
                                             self._raw(pair, "4h", dataframe, pair), self._raw(pair, "1d", dataframe, pair))
                cols = strategy_columns(spec.config, frames[tf], tf, sid)
                m = merge_onto_base(dataframe, self.timeframe, cols, tf, sid)
                for c in m.columns:
                    dataframe[c] = m[c].to_numpy()
            except Exception:
                logger.exception("V2 signal computation failed for %s on %s -> no signal (fail closed)", sid, pair)
                dataframe[f"e_{sid}"] = False
                dataframe[f"x_{sid}"] = False
        if frames:
            any_frame = next(iter(frames.items()))
            from trademind.research.features_v2 import causal_merge
            reg = causal_merge(dataframe, self.timeframe, any_frame[1][["date", "reg_gate"]], any_frame[0], ["reg_gate"], "v2_")
            dataframe["v2_regime"] = reg["v2_reg_gate"].fillna("unknown").to_numpy()
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["enter_long"] = 0
        dataframe["enter_tag"] = None
        taken = np.zeros(len(dataframe), dtype=bool)
        for spec in self.v2_approved:
            col = f"e_{spec.id}"
            if col not in dataframe:
                continue
            ok = dataframe[col].to_numpy(bool) & ~taken
            if spec.allowed_regimes:
                ok &= dataframe["v2_regime"].isin(spec.allowed_regimes).to_numpy()
            dataframe.loc[ok, "enter_long"] = 1
            dataframe.loc[ok, "enter_tag"] = f"v2:{spec.id}"
            dataframe.loc[ok, "tm_stop_frac"] = dataframe.loc[ok, f"s_{spec.id}"]
            taken |= ok
        self._log_decision(dataframe, metadata["pair"])
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return dataframe  # per-trade strategy exits are handled in custom_exit

    # ------------------------------------------------------------------ risk gate integration
    def entry_tag_expected(self, row: Any) -> str:
        tag = row.get("enter_tag")
        return tag if isinstance(tag, str) and tag[3:] in {s.id for s in self.v2_approved} else self.ENTRY_TAG

    def _market_context(self, pair: str, now: datetime, rate: float, entry_tag: str | None):  # type: ignore[no-untyped-def]
        ctx = super()._market_context(pair, now, rate, entry_tag)
        row = self._last_row(pair)
        expected = self.entry_tag_expected(row)
        has_signal = int(row.get("enter_long", 0) or 0) == 1 and row.get("enter_tag") == expected and expected != self.ENTRY_TAG
        from dataclasses import replace
        return replace(ctx, expected_tag=expected, has_signal=has_signal)

    def custom_exit(self, pair: str, trade: Trade, current_time: datetime, current_rate: float,
                    current_profit: float, **kwargs: Any) -> str | None:
        try:
            stop_frac = self._trade_stop_frac(trade)
            if current_rate <= trade.open_rate * (1 - stop_frac):
                return "stop_gap_exit"
            sid = (trade.enter_tag or "")[3:]
            spec = self.v2_specs.get(sid)
            if spec is None:
                return super().custom_exit(pair, trade, current_time, current_rate, current_profit, **kwargs)
            tp_r, hold = exit_rules(spec.family, spec.params)
            if tp_r and current_profit >= float(tp_r) * stop_frac:
                return "take_profit"
            if current_time - trade.open_date_utc >= timedelta(minutes=int(hold) * TF_MINUTES[spec.tf]):
                return "time_limit"
            row = self._last_row(pair)
            if bool(row.get(f"x_{sid}", False)):
                return "strategy_exit_signal"
        except Exception:
            logger.exception("V2 custom_exit failed for %s", pair)
        return None

    # ------------------------------------------------------------------ audit
    def _log_decision(self, df: DataFrame, pair: str) -> None:
        if self._is_backtest() or df.empty:
            return
        try:
            row = df.iloc[-1]
            now = datetime.now(UTC)
            snap = self._snapshot(now)
            blocks = self.risk.global_block_reasons(now, snap) + list(self._process_blocks)
            blocks = [b for b in blocks if b != "max_open_trades"]
            open_t = [t for t in Trade.get_trades_proxy(is_open=True) if t.pair == pair]
            sig = lambda specs: {s.id: {"entry": bool(row.get(f"e_{s.id}", False)), "exit": bool(row.get(f"x_{s.id}", False)),  # noqa: E731
                                        "allowed_regimes": list(s.allowed_regimes)} for s in specs}
            d = decide(pair, row["date"].to_pydatetime() + timedelta(minutes=TF_MINUTES[self.timeframe]),
                       global_blocks=blocks, in_position=bool(open_t),
                       position_strategy=(open_t[0].enter_tag or "")[3:] if open_t else None,
                       approved_signals=sig(self.v2_approved), shadow_signals=sig(self.v2_shadow),
                       regime=str(row.get("v2_regime")), approved_ids=[s.id for s in self.v2_approved])
            self.risk.store.log_decision(now, pair, "decision", d.action == "BUY", [d.action, *d.reasons],
                                         {"decision": d.to_dict()})
            self.risk.store.record_signal(pair, row["date"].to_pydatetime(), None, None, None, d.action == "BUY",
                                          None, {"decision": d.action, "regime": d.regime, "strategy": d.strategy,
                                                 "reasons": d.reasons, "shadow_entries": d.shadow_signals}, now)
            key = f"{d.action}|{d.strategy}"
            if self.v2_last_decision.get(pair) != key and d.action in ("BUY", "SELL", "SUSPEND") and self.notifier:
                self.notifier.send(f"decision_{d.action.lower()}", f"{pair}: {d.action}", {"reasons": "; ".join(d.reasons)[:300]})
            self.v2_last_decision[pair] = key
            if d.shadow_signals:
                self.risk.store.log_event(now, "info", "shadow_signal", f"{pair}: {d.shadow_signals}",
                                          {"regime": d.regime})
        except Exception:
            logger.exception("decision audit failed for %s", pair)

    def model_validity(self, pair: str, row: Any, now: Any) -> tuple[bool, str]:
        return True, "rules_based"

    @staticmethod
    def registry_summary(path: str = "config/approved_strategies.json") -> dict[str, Any]:
        p = Path(path)
        return json.loads(p.read_text()) if p.exists() else {}
