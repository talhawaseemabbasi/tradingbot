"""V3 research engine pieces (config/research_v3.json). Reuses the V2 engine unchanged; adds only what V3 needs:
C3 config trades (trailing exits), C3 random-entry benchmark, the pre-registered DSR de-noising correction,
portfolio conflict resolution and the relative-momentum filter."""

from __future__ import annotations

import math
import zlib
from typing import Any

import numpy as np
import pandas as pd
import scipy.stats as sps

from trademind.research.engine import Market
from trademind.research.simulator import CostModel, missed_mask, select_non_overlapping, sized_return, trades_frame
from trademind.research.stats_v2 import sharpe
from trademind.research.strategies_v2 import StrategyConfig
from trademind.research_v3.simulator_v3 import outcomes_v3
from trademind.research_v3.strategies_v3 import signals_v3

EULER = 0.5772156649015329
TF_HOURS = {"15m": 0.25, "1h": 1, "4h": 4, "1d": 24}


def _arr(fr: pd.DataFrame) -> list[np.ndarray]:
    return [fr[k].to_numpy(float) for k in ("open", "high", "low", "close")]


def config_trades_v3(cfg: StrategyConfig, market: Market, cost: CostModel, tag: str) -> pd.DataFrame:
    """All trades of one fixed C3 configuration over the (truncated) development history, one position per pair."""
    out = []
    for pair, fr in market.frames.items():
        s = signals_v3(cfg, fr, market.tf)
        bars = np.flatnonzero(s.entry & np.isfinite(s.stop))
        if cost.missed_fill_rate > 0:
            bars = bars[missed_mask(len(bars), cost.missed_fill_rate, cost.seed, salt=zlib.crc32(pair.encode()) % 1000)]
        o = outcomes_v3(*_arr(fr), s, bars, cost)
        take = select_non_overlapping(o)
        t = trades_frame(o, take, fr["date"], market.tf, pair, tag)
        sb = t["signal_bar"].to_numpy() if len(t) else np.array([], dtype=int)
        for col in ("gate", "trend", "vol", "strength", "uncertain"):
            t[col] = fr[f"reg_{col}"].to_numpy()[sb] if len(t) else []
        out.append(t)
    df = pd.concat(out, ignore_index=True) if out else pd.DataFrame()
    if len(df):
        df["r"] = sized_return(df["ret_net"], df["stop_frac"], cost.per_side)
    return df.sort_values("entry_time").reset_index(drop=True) if len(df) else df


def random_benchmark_v3(market: Market, oos: pd.DataFrame, cfg_lookup: dict[str, StrategyConfig], cost: CostModel,
                        draws: int, seed: int) -> np.ndarray:
    """Same construction as the V2 random-entry benchmark (same pair/block counts, same exit rules incl. trailing)."""
    if not len(oos):
        return np.array([])
    rng = np.random.default_rng(seed)
    cache: dict[tuple[str, str], Any] = {}
    groups = list(oos.groupby(["pair", "block", "config"]))
    means = np.empty(draws)
    for d in range(draws):
        rs = []
        for (pair, blk, key), g in groups:
            fr = market.frames[pair]
            ck = (pair, key)
            if ck not in cache:
                s = signals_v3(cfg_lookup[key], fr, market.tf)
                cache[ck] = outcomes_v3(*_arr(fr), s, np.flatnonzero(np.isfinite(s.stop)), cost)
            o_all = cache[ck]
            b0 = pd.Timestamp(blk, tz="UTC")
            b1 = b0 + pd.DateOffset(months=6)
            dates = fr["date"].dt.tz_localize(None).to_numpy()
            sb = o_all.signal_bar
            in_blk = np.flatnonzero((dates[sb] >= b0.tz_localize(None).to_datetime64()) & (dates[sb] < b1.tz_localize(None).to_datetime64()))
            if len(in_blk) == 0:
                continue
            pick = np.sort(rng.choice(in_blk, size=min(len(in_blk), len(g) * 3), replace=False))
            flat, got = -1, []
            for i in pick:
                if o_all.entry_bar[i] > flat:
                    got.append(i)
                    flat = o_all.exit_bar[i]
                if len(got) >= len(g):
                    break
            got_a = np.asarray(got, dtype=np.int64)
            rs.append(sized_return(o_all.ret_net[got_a], o_all.stop[got_a], cost.per_side))
        means[d] = np.concatenate(rs).mean() if rs else np.nan
    return means


def deflated_sharpe_v3(x: np.ndarray, trial_sharpes: list[float], trial_n: list[int], n_trials: int) -> dict[str, Any]:
    """Pre-registered V3 correction: Var(SR) across trials is de-noised by subtracting the mean sampling variance
    1/n_i of those trials (floored at 0) before computing the expected maximum Sharpe SR0."""
    x = np.asarray(x, dtype=float)
    sr = sharpe(x)
    pairs = [(s, n) for s, n in zip(trial_sharpes, trial_n, strict=True) if s is not None and np.isfinite(s) and n and n > 1]
    if sr is None or len(pairs) < 2 or n_trials < 2:
        return {"sr": sr, "sr0": None, "dsr_prob": None}
    srs = np.array([p[0] for p in pairs])
    raw_var = float(np.var(srs, ddof=1))
    noise = float(np.mean([1.0 / p[1] for p in pairs]))
    v = max(raw_var - noise, 0.0)
    z1 = sps.norm.ppf(1 - 1.0 / n_trials)
    z2 = sps.norm.ppf(1 - 1.0 / (n_trials * math.e))
    sr0 = math.sqrt(v) * ((1 - EULER) * z1 + EULER * z2)
    t = len(x)
    g3 = float(sps.skew(x))
    g4 = float(sps.kurtosis(x, fisher=False))
    denom = math.sqrt(max(1e-12, 1 - g3 * sr + (g4 - 1) / 4 * sr**2))
    prob = float(sps.norm.cdf((sr - sr0) * math.sqrt(t - 1) / denom))
    return {"sr": sr, "sr0": sr0, "dsr_prob": prob, "raw_trial_var": raw_var, "noise_var": noise, "denoised_var": v,
            "n_trials": n_trials}


def relative_momentum_mask(trades: pd.DataFrame, frames: dict[str, pd.DataFrame], n: int = 30) -> np.ndarray:
    """True where the trade's pair n-bar return at the signal bar >= the other pair's (same timeframe/candle)."""
    if not len(trades):
        return np.zeros(0, dtype=bool)
    rets = {p: pd.Series((fr["close"] / fr["close"].shift(n) - 1).to_numpy(), index=fr["date"]) for p, fr in frames.items()}
    ok = np.zeros(len(trades), dtype=bool)
    for i, (pair, sb) in enumerate(zip(trades["pair"], trades["signal_bar"], strict=True)):
        fr = frames[pair]
        d = fr["date"].iloc[int(sb)]
        own = rets[pair].get(d)
        others = [rets[p].get(d) for p in frames if p != pair]
        ok[i] = bool(own is not None and np.isfinite(own) and others and all(o is not None and np.isfinite(o) and own >= o for o in others))
    return ok


def combine_portfolio(members: list[tuple[str, pd.DataFrame]], max_positions: int = 2, risk: float = 0.005,
                      max_open_risk: float = 0.01) -> pd.DataFrame:
    """Pre-registered conflict resolution: earliest entry first, ties by member order; one position per pair,
    at most `max_positions` open, aggregate open risk <= max_open_risk (each trade risks `risk`)."""
    parts = []
    for prio, (name, t) in enumerate(members):
        if len(t):
            x = t.copy()
            x["member"] = name
            x["priority"] = prio
            parts.append(x)
    if not parts:
        return pd.DataFrame()
    allt = pd.concat(parts, ignore_index=True).sort_values(["entry_time", "priority"]).reset_index(drop=True)
    open_: list[tuple[pd.Timestamp, str]] = []
    keep = []
    for i, row in allt.iterrows():
        now = row["entry_time"]
        open_ = [(x, p) for x, p in open_ if x > now]
        if any(p == row["pair"] for _, p in open_):
            continue
        if len(open_) >= max_positions or (len(open_) + 1) * risk > max_open_risk + 1e-12:
            continue
        open_.append((row["exit_time"], row["pair"]))
        keep.append(i)
    return allt.loc[keep].reset_index(drop=True)


def member_random_benchmark(per_member: list[tuple[pd.DataFrame, np.ndarray]]) -> np.ndarray:
    """Portfolio random benchmark (approximation, documented): count-weighted mean of member-wise random draws."""
    per_member = [(t, m) for t, m in per_member if len(t) and len(m)]
    if not per_member:
        return np.array([])
    draws = min(len(m) for _, m in per_member)
    w = np.array([len(t) for t, _ in per_member], dtype=float)
    stack = np.vstack([m[:draws] for _, m in per_member])
    return (w[:, None] * stack).sum(axis=0) / w.sum()


def correlation_summary(members: dict[str, pd.DataFrame], start: str, end: str) -> dict[str, Any]:
    """Daily P&L correlations between members (sized returns booked on exit day)."""
    idx = pd.date_range(pd.Timestamp(start, tz="UTC"), pd.Timestamp(end, tz="UTC"), freq="1D")
    daily = pd.DataFrame({k: (t.groupby(t["exit_time"].dt.floor("D"))["r"].sum().reindex(idx, fill_value=0.0)
                              if len(t) else pd.Series(0.0, index=idx)) for k, t in members.items()})
    active = daily.loc[(daily != 0).any(axis=1)]
    corr = active.corr() if len(active) > 2 else daily.corr()
    overlap = {}
    keys = list(members)
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            ta, tb = members[a], members[b]
            if not len(ta) or not len(tb):
                overlap[f"{a}|{b}"] = None
                continue
            n = 0
            for _, r in ta.iterrows():
                same = tb[(tb["pair"] == r["pair"]) & (tb["entry_time"] < r["exit_time"]) & (tb["exit_time"] > r["entry_time"])]
                n += int(len(same) > 0)
            overlap[f"{a}|{b}"] = n / len(ta)
    return {"daily_pnl_correlation": {a: {b: (None if pd.isna(corr.loc[a, b]) else float(corr.loc[a, b])) for b in corr.columns}
                                      for a in corr.index},
            "share_of_trades_overlapping_same_pair": overlap}
