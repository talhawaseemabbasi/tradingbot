"""V3 pre-registered breakout family C3 (config/research_v3.json) — shared by research and production.

Base rule = V2 Donchian breakout with the V2-preferred fixed settings (volume z >= 1.5, 2 x ATR stop, 0.1 ATR
false-break filter, ATR14 > ATR50 volatility expansion, 100-bar time limit). Grid:
  n             20 | 55                      Donchian entry period (prior bars)
  exit          donchian_half | trailing_3atr
  htf_trend     False | True                 higher-timeframe close > EMA50 (causal)
  quality_filter False | True                no entries in 'stress' regime, and ATR14% >= 4 x round-trip cost
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from trademind.research.strategies_v2 import STOP_BOUNDS, Signals, StrategyConfig

ROUND_TRIP_COST = 0.003
GRIDS_V3: dict[str, dict[str, list[Any]]] = {
    "C3_breakout": {"n": [20, 55], "exit": ["donchian_half", "trailing_3atr"], "htf_trend": [False, True],
                    "quality_filter": [False, True]},
}


@dataclass
class SignalsV3(Signals):
    trail_abs: np.ndarray | None = None  # absolute trailing distance (price units) fixed at the signal bar


def grid_v3() -> list[StrategyConfig]:
    g = GRIDS_V3["C3_breakout"]
    keys = list(g)
    return [StrategyConfig("C3_breakout", tuple(zip(keys, vals, strict=True))) for vals in itertools.product(*(g[k] for k in keys))]


def _b(x: Any) -> np.ndarray:
    return np.nan_to_num(np.asarray(x, dtype=float), nan=0.0).astype(bool)


def signals_v3(cfg: StrategyConfig, ind: pd.DataFrame, tf: str) -> SignalsV3:
    if cfg.family != "C3_breakout":
        raise ValueError(cfg.family)
    p = cfg.p
    n = int(p["n"])
    c = ind["close"]
    level = ind[f"dc_high_{n}"]
    expanding = ind["atr14"] > ind["atr50"]
    entry = (c > level + 0.1 * ind["atr14"]) & (ind["vol_z"] > 1.5) & expanding & (ind["volume"] > 0)
    if p["htf_trend"]:
        entry &= ind.get("htf_trend_up", pd.Series(0.0, index=ind.index)).fillna(0.0) > 0.5
    if p["quality_filter"]:
        gate = ind.get("reg_gate", pd.Series("unknown", index=ind.index))
        entry &= (gate != "stress") & (ind["atr_pct"] >= 4 * ROUND_TRIP_COST)
    lo, hi = STOP_BOUNDS[tf]
    stop = np.clip((2.0 * ind["atr_pct"]).to_numpy(dtype=float), lo, hi)
    half = {20: 10, 55: 27}[n]
    if p["exit"] == "donchian_half":
        return SignalsV3(_b(entry), _b(c < ind[f"dc_low_{half}"]), stop, None, 100, f"C3|dc{half}", None)
    trail = (3.0 * ind["atr14"]).to_numpy(dtype=float)
    return SignalsV3(_b(entry), None, stop, None, 100, "C3|trail3", trail)


def exit_rules_v3(params: dict[str, Any]) -> tuple[float | None, int]:
    return None, 100
