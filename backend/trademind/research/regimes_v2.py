"""Causal market-regime detection (computed on 4h candles, cross-checked with 1d).

Labels per closed 4h candle (only past data):
* trend: bull (close > EMA200 and EMA50 rising > 1% over 30 bars), bear (mirror), else sideways
* strength: strong if ADX(14) >= 25 else weak
* vol: high / normal / low from the rank of 30-bar realised vol within the trailing 540 bars (90 days)
* stress: drawdown > 20% from the trailing 180-bar (30-day) high, or vol rank > 0.95 with a 30-bar return < -10%
* uncertain: the 4h trend disagrees with the daily trend (daily close vs daily EMA50)
* gate: the coarse label used for regime gating: stress > bull/bear/sideways
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from trademind import features as F
from trademind.research.features_v2 import adx, causal_merge

GATE_LABELS = ["bull", "bear", "sideways", "stress"]


def regimes_4h(h4: pd.DataFrame, d1: pd.DataFrame) -> pd.DataFrame:
    c = h4["close"]
    ema50, ema200 = F.ema(c, 50), F.ema(c, 200)
    slope = ema50 / ema50.shift(30) - 1
    trend = np.where((c > ema200) & (slope > 0.01), "bull", np.where((c < ema200) & (slope < -0.01), "bear", "sideways"))
    trend = pd.Series(trend, index=h4.index).where(ema200.notna() & slope.notna(), "unknown")
    a = adx(h4, 14)["adx"]
    strength = pd.Series(np.where(a >= 25, "strong", "weak"), index=h4.index).where(a.notna(), "unknown")
    lr = np.log(c / c.shift(1))
    rv = lr.rolling(30, min_periods=30).std(ddof=0)
    rank = rv.rolling(540, min_periods=180).rank(pct=True)
    vol = pd.Series(np.where(rank > 0.8, "high", np.where(rank < 0.2, "low", "normal")), index=h4.index).where(
        rank.notna(), "unknown")
    dd = c / c.rolling(180, min_periods=60).max() - 1
    ret30 = c / c.shift(30) - 1
    stress = ((dd < -0.20) | ((rank > 0.95) & (ret30 < -0.10))).fillna(False)
    out = pd.DataFrame({"date": h4["date"], "trend": trend, "strength": strength, "vol": vol,
                        "stress": stress.astype(bool), "vol_rank": rank})
    dc = d1["close"]
    d_trend = pd.DataFrame({"date": d1["date"], "d_trend": np.where(dc > F.ema(dc, 50), "bull", "bear")})
    d_trend.loc[F.ema(dc, 50).isna(), "d_trend"] = "unknown"
    merged = causal_merge(out, "4h", d_trend, "1d", ["d_trend"], "")
    out["uncertain"] = ((out["trend"].isin(["bull", "bear"])) & (merged["d_trend"] != out["trend"])
                        & (merged["d_trend"] != "unknown"))
    out["gate"] = np.where(out["stress"], "stress", out["trend"])
    return out


def attach_regimes(base: pd.DataFrame, base_tf: str, reg: pd.DataFrame) -> pd.DataFrame:
    cols = ["trend", "strength", "vol", "stress", "uncertain", "gate", "vol_rank"]
    if base_tf in ("4h",):
        m = causal_merge(base, base_tf, reg, "4h", cols, "reg_")
    elif base_tf == "1d":
        # A daily decision sees every 4h candle that closed by the daily close.
        m = causal_merge(base, base_tf, reg, "4h", cols, "reg_")
    else:
        m = causal_merge(base, base_tf, reg, "4h", cols, "reg_")
    for c in ("reg_trend", "reg_strength", "reg_vol", "reg_gate"):
        m[c] = m[c].fillna("unknown")
    return m
