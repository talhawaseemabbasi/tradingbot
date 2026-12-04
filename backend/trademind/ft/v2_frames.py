"""Build the research feature/regime frame from Freqtrade-provided candles (live, paper and backtest).

Same functions as the research engine (features_v2, regimes_v2, strategies_v2), so what trades is what
was validated. Only closed candles are used (Freqtrade drops the open candle).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from trademind.research import features_v2 as FV
from trademind.research.regimes_v2 import attach_regimes, regimes_4h
from trademind.research.strategies_v2 import STOP_BOUNDS, StrategyConfig, signals


def build_frame(tf: str, raw: pd.DataFrame, raw_htf: pd.DataFrame, raw_btc: pd.DataFrame, raw_4h: pd.DataFrame,
                raw_1d: pd.DataFrame) -> pd.DataFrame:
    ind = FV.indicators(raw)
    htf_tf = FV.HIGHER_TF[tf]
    htf = FV.htf_features(FV.indicators(raw_htf))
    h = FV.causal_merge(ind, tf, htf, htf_tf, ["close_ema50", "ret_4", "adx", "trend_up"], "htf_")
    reg = attach_regimes(ind, tf, regimes_4h(raw_4h, raw_1d))
    btc = FV.indicators(raw_btc)
    ctx = pd.DataFrame({"date": btc["date"], "ret_16": np.log(btc["close"] / btc["close"].shift(16)),
                        "close_ema200": btc["close"] / btc["ema200"] - 1})
    b = FV.causal_merge(ind, tf, ctx, tf, ["ret_16", "close_ema200"], "btc_")
    return pd.concat([ind, h, b, reg], axis=1)


def strategy_signals(cfg: StrategyConfig, frame: pd.DataFrame, tf: str):  # type: ignore[no-untyped-def]
    """V2 families from research.strategies_v2; V3 families (C3_breakout) from research_v3.strategies_v3."""
    from trademind.research_v3.strategies_v3 import GRIDS_V3, signals_v3

    return signals_v3(cfg, frame, tf) if cfg.family in GRIDS_V3 else signals(cfg, frame, tf)


def strategy_columns(cfg: StrategyConfig, frame: pd.DataFrame, tf: str, sid: str) -> pd.DataFrame:
    s = strategy_signals(cfg, frame, tf)
    lo, hi = STOP_BOUNDS[tf]
    return pd.DataFrame({
        "date": frame["date"],
        f"e_{sid}": s.entry & np.isfinite(s.stop),
        f"x_{sid}": s.exit if s.exit is not None else np.zeros(len(frame), dtype=bool),
        f"s_{sid}": np.clip(s.stop, lo, hi),
        f"t_{sid}": frame["date"],
    })


def merge_onto_base(base: pd.DataFrame, base_tf: str, cols: pd.DataFrame, tf: str, sid: str) -> pd.DataFrame:
    """Causal merge; an entry fires only on the first base candle after a NEW signal candle closed."""
    names = [f"e_{sid}", f"x_{sid}", f"s_{sid}", f"t_{sid}"]
    m = FV.causal_merge(base, base_tf, cols, tf, names, "")
    fresh = m[f"t_{sid}"].ne(m[f"t_{sid}"].shift(1))
    m[f"e_{sid}"] = m[f"e_{sid}"].fillna(False).astype(bool) & fresh
    m[f"x_{sid}"] = m[f"x_{sid}"].fillna(False).astype(bool)
    return m
