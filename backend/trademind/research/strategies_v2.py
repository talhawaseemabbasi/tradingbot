"""Deterministic strategy families A-E (G = A-E on 4h/1d) with the PRE-REGISTERED parameter grids.

Each config maps an indicator frame (closed candles only) to:
  entry  : bool array, signal on the CLOSE of bar t (executed at open of t+1 by the simulator)
  exit   : bool array or None, exit signal on the close of bar t
  stop   : float array, stop distance as a fraction of price (ATR multiple, clipped per timeframe)
  tp_r   : take-profit as a multiple of the stop distance, or None
  hold   : maximum holding period in bars
These functions are shared by the research engine and the production decision engine.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

STOP_BOUNDS = {"5m": (0.003, 0.02), "15m": (0.004, 0.03), "1h": (0.006, 0.05), "4h": (0.01, 0.08), "1d": (0.02, 0.12)}


@dataclass(frozen=True)
class StrategyConfig:
    family: str
    params: tuple[tuple[str, Any], ...]

    @property
    def p(self) -> dict[str, Any]:
        return dict(self.params)

    @property
    def key(self) -> str:
        return self.family + "|" + ",".join(f"{k}={v}" for k, v in self.params)


@dataclass
class Signals:
    entry: np.ndarray
    exit: np.ndarray | None
    stop: np.ndarray
    tp_r: float | None
    hold: int
    exit_key: str = field(default="")


GRIDS: dict[str, dict[str, list[Any]]] = {
    "A_trend": {"ema": [(20, 50), (10, 30)], "adx_min": [20, 25], "stop_atr": [2.0, 3.0]},
    "B_mean_reversion": {"rsi_low": [25, 30], "bb_std": [2.0, 2.5], "stop_atr": [1.5, 2.5],
                         "regime_filter": ["range_adx_lt_25", "uptrend_close_gt_ema200"]},
    "C_breakout": {"n": [20, 55], "vz_min": [0.5, 1.5], "stop_atr": [2.0, 3.0]},
    "D_momentum": {"roc_n": [12, 48], "z_min": [1.0, 2.0], "stop_atr": [2.0, 3.0]},
    "E_pullback": {"rsi_pb": [40, 50], "tp_r": [1.5, 2.5], "stop_atr": [1.5, 2.5]},
}
FAMILIES = list(GRIDS)


def grid(family: str) -> list[StrategyConfig]:
    g = GRIDS[family]
    keys = list(g)
    return [StrategyConfig(family, tuple(zip(keys, vals, strict=True))) for vals in itertools.product(*(g[k] for k in keys))]


def permissive(family: str) -> StrategyConfig:
    """First grid point of each family (pre-registered base for meta-labeling)."""
    return grid(family)[0]


def _stop(ind: pd.DataFrame, mult: float, tf: str) -> np.ndarray:
    lo, hi = STOP_BOUNDS[tf]
    return np.clip((mult * ind["atr_pct"]).to_numpy(dtype=float), lo, hi)


def _cross_up(a: pd.Series, b: pd.Series) -> pd.Series:
    return (a > b) & (a.shift(1) <= b.shift(1))


def _b(x: pd.Series | np.ndarray) -> np.ndarray:
    return np.nan_to_num(np.asarray(x, dtype=float), nan=0.0).astype(bool)


def signals(cfg: StrategyConfig, ind: pd.DataFrame, tf: str) -> Signals:
    p = cfg.p
    c = ind["close"]
    vol_ok = ind["volume"] > 0
    htf_up = ind.get("htf_trend_up", pd.Series(1.0, index=ind.index)).fillna(0.0) > 0.5
    if cfg.family == "A_trend":
        f, s = p["ema"]
        ef, es = ind[f"ema{f}"], ind[f"ema{s}"]
        entry = _cross_up(ef, es) & (c > ind["ema200"]) & (ind["adx14"] > p["adx_min"]) & (ind["vol_z"] > 0) & htf_up & vol_ok
        ex = ef < es
        return Signals(_b(entry), _b(ex), _stop(ind, p["stop_atr"], tf), None, 100, f"A|{f}-{s}")
    if cfg.family == "B_mean_reversion":
        bb_low = ind[f"bb_low_{p['bb_std']}"]
        filt = (ind["adx14"] < 25) if p["regime_filter"] == "range_adx_lt_25" else (c > ind["ema200"])
        entry = (ind["rsi14"] < p["rsi_low"]) & (c < bb_low) & filt & vol_ok
        ex = c > ind["bb_mid"]
        return Signals(_b(entry), _b(ex), _stop(ind, p["stop_atr"], tf), 2.0, 24, "B|bbmid")
    if cfg.family == "C_breakout":
        n = p["n"]
        level = ind[f"dc_high_{n}"]
        expanding = ind["atr14"] > ind["atr50"]
        entry = (c > level + 0.1 * ind["atr14"]) & (ind["vol_z"] > p["vz_min"]) & expanding & vol_ok
        half = {20: 10, 55: 27}[n]
        ex = c < ind[f"dc_low_{half}"]
        return Signals(_b(entry), _b(ex), _stop(ind, p["stop_atr"], tf), None, 100, f"C|{half}")
    if cfg.family == "D_momentum":
        n = p["roc_n"]
        entry = _cross_up(ind[f"roc{n}_z"], pd.Series(p["z_min"], index=ind.index)) & (ind["mom_persist_24"] > 0.5) & htf_up & vol_ok
        ex = ind[f"roc{n}"] < 0
        return Signals(_b(entry), _b(ex), _stop(ind, p["stop_atr"], tf), None, int(n), f"D|{n}")
    if cfg.family == "E_pullback":
        uptrend = (ind["ema50"] > ind["ema200"]) & (ind["ema50"] > ind["ema50"].shift(10)) & (ind["adx14"] > 20)
        dipped = (ind["low"] <= ind["ema20"]) & (ind["rsi14"] < p["rsi_pb"])
        recovery = (c > ind["open"]) & (c > ind["high"].shift(1))
        entry = uptrend & dipped.shift(1).fillna(False).astype(bool) & recovery & vol_ok
        return Signals(_b(entry), None, _stop(ind, p["stop_atr"], tf), float(p["tp_r"]), 48, "E|none")
    raise ValueError(cfg.family)


def ema_baseline(ind: pd.DataFrame, tf: str) -> Signals:
    """V1 EMA baseline rule (fixed, no selection): EMA20/50 cross above EMA200, 2 ATR stop, 1.5R, 8 bars."""
    c = ind["close"]
    entry = _cross_up(ind["ema20"], ind["ema50"]) & (c > ind["ema200"]) & (ind["volume"] > 0)
    return Signals(_b(entry), _b(ind["ema20"] < ind["ema50"]), _stop(ind, 2.0, tf), 1.5, 8, "EMA|v1")
