"""V2 research engine: market loading, per-config trades, nested walk-forward, gating, benchmarks, evaluation."""

from __future__ import annotations

import json
import logging
import zlib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from trademind.research import features_v2 as FV
from trademind.research.regimes_v2 import attach_regimes, regimes_4h
from trademind.research.simulator import (
    CostModel,
    missed_mask,
    outcomes,
    reprice,
    select_non_overlapping,
    sized_return,
    trades_frame,
)
from trademind.research.stats_v2 import (
    bootstrap_mean,
    equity_drawdown,
    max_consecutive_losses,
    profit_factor,
    sharpe,
)
from trademind.research.strategies_v2 import Signals, StrategyConfig, signals

logger = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[3]


# ----------------------------------------------------------------------------------------------- data
def load_raw(pair: str, tf: str, data_dir: Path) -> pd.DataFrame:
    f = data_dir / f"{pair.replace('/', '_')}-{tf}.feather"
    df = pd.read_feather(f)
    df["date"] = pd.to_datetime(df["date"], utc=True)
    return df.sort_values("date").drop_duplicates("date").reset_index(drop=True)


@dataclass
class Market:
    tf: str
    frames: dict[str, pd.DataFrame]  # pair -> indicators + features + htf + btc + regimes
    feature_cols: list[str] = field(default_factory=list)


def build_market(tf: str, pairs: list[str], data_dir: Path, end: str | None = None) -> Market:
    """Indicators/features for each pair, causal HTF + BTC context + regimes. `end` truncates data (exclusive)."""
    frames: dict[str, pd.DataFrame] = {}
    cut = pd.Timestamp(end, tz="UTC") if end else None

    def raw(pair: str, t: str) -> pd.DataFrame:
        if t == "1w":
            d = raw(pair, "1d")
            return FV.resample_weekly(d)
        d = load_raw(pair, t, data_dir)
        return d[d["date"] < cut].reset_index(drop=True) if cut is not None else d

    btc_ind = FV.indicators(raw("BTC/USDT", tf))
    btc_ctx = pd.DataFrame({"date": btc_ind["date"], "ret_16": np.log(btc_ind["close"] / btc_ind["close"].shift(16)),
                            "close_ema200": btc_ind["close"] / btc_ind["ema200"] - 1})
    for pair in pairs:
        ind = FV.indicators(raw(pair, tf))
        feats = FV.feature_frame(ind)
        htf_tf = FV.HIGHER_TF[tf]
        htf = FV.htf_features(FV.indicators(raw(pair, htf_tf)))
        h = FV.causal_merge(ind, tf, htf, htf_tf, ["close_ema50", "ret_4", "adx", "trend_up"], "htf_")
        b = FV.causal_merge(ind, tf, btc_ctx, tf, ["ret_16", "close_ema200"], "btc_")
        reg = attach_regimes(ind, tf, regimes_4h(raw(pair, "4h"), raw(pair, "1d")))
        frame = pd.concat([ind, feats.add_prefix("f_"), h, b, reg], axis=1)
        frame["f_htf_close_ema50"] = frame["htf_close_ema50"]
        frame["f_htf_ret_4"] = frame["htf_ret_4"]
        frame["f_htf_adx"] = frame["htf_adx"]
        frame["f_btc_ret_16"] = frame["btc_ret_16"]
        frame["f_btc_close_ema200"] = frame["btc_close_ema200"]
        fcols = [c for c in frame.columns if c.startswith("f_")]
        frame[fcols] = frame[fcols].astype("float32")
        frames[pair] = frame
    return Market(tf, frames, [f"f_{c}" for c in FV.ALL_FEATURES])


# ----------------------------------------------------------------------------------------------- trades
def config_trades(cfg: StrategyConfig | None, sig_fn: Any, market: Market, cost: CostModel, tag: str,
                  start: pd.Timestamp | None = None) -> pd.DataFrame:
    """All trades of one fixed configuration over the whole history (one position per pair)."""
    out = []
    for pair, fr in market.frames.items():
        s: Signals = sig_fn(fr) if cfg is None else signals(cfg, fr, market.tf)
        entry = s.entry & np.isfinite(s.stop)
        if start is not None:
            entry &= (fr["date"] >= start).to_numpy()
        bars = np.flatnonzero(entry)
        if cost.missed_fill_rate > 0:
            bars = bars[missed_mask(len(bars), cost.missed_fill_rate, cost.seed, salt=zlib.crc32(pair.encode()) % 1000)]
        o = outcomes(fr["open"].to_numpy(float), fr["high"].to_numpy(float), fr["low"].to_numpy(float),
                     fr["close"].to_numpy(float), s, bars, cost)
        take = select_non_overlapping(o)
        t = trades_frame(o, take, fr["date"], market.tf, pair, tag)
        t["gate"] = fr["reg_gate"].to_numpy()[t["signal_bar"].to_numpy()] if len(t) else []
        t["trend"] = fr["reg_trend"].to_numpy()[t["signal_bar"].to_numpy()] if len(t) else []
        t["vol"] = fr["reg_vol"].to_numpy()[t["signal_bar"].to_numpy()] if len(t) else []
        t["strength"] = fr["reg_strength"].to_numpy()[t["signal_bar"].to_numpy()] if len(t) else []
        t["uncertain"] = fr["reg_uncertain"].to_numpy()[t["signal_bar"].to_numpy()] if len(t) else []
        out.append(t)
    df = pd.concat(out, ignore_index=True) if out else pd.DataFrame()
    if len(df):
        df["r"] = sized_return(df["ret_net"], df["stop_frac"], cost.per_side)
    return df.sort_values("entry_time").reset_index(drop=True) if len(df) else df


def blocks(start: str, end: str, months: int) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    s, e = pd.Timestamp(start, tz="UTC"), pd.Timestamp(end, tz="UTC")
    out = []
    while s < e:
        n = min(s + pd.DateOffset(months=months), e)
        out.append((s, n))
        s = n
    return out


def train_score(t: pd.DataFrame, min_trades: int = 30) -> float:
    if len(t) < min_trades:
        return -np.inf
    r = t["r"].to_numpy()
    sd = r.std(ddof=1)
    if r.mean() <= 0 or sd == 0:
        return -np.inf
    return float(r.mean() / sd * np.sqrt(len(r)))


def walk_forward(cfg_trades: dict[str, pd.DataFrame], blks: list[tuple[pd.Timestamp, pd.Timestamp]],
                 embargo_days: int, train_start: str) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """Nested selection: for each OOS block choose the config with the best TRAINING score using only trades
    that closed before block_start - embargo; abstain (no trades) if no config has positive training edge."""
    ts = pd.Timestamp(train_start, tz="UTC")
    emb = pd.Timedelta(days=embargo_days)
    chosen, log = [], []
    for b0, b1 in blks:
        best_key, best = None, -np.inf
        for key, t in cfg_trades.items():
            if not len(t):
                continue
            tr = t[(t["entry_time"] >= ts) & (t["exit_time"] < b0 - emb)]
            sc = train_score(tr)
            if sc > best:
                best_key, best = key, sc
        log.append({"block_start": str(b0.date()), "block_end": str(b1.date()), "selected": best_key,
                    "train_score": None if best_key is None else best})
        if best_key is None:
            continue
        t = cfg_trades[best_key]
        oos = t[(t["entry_time"] >= b0) & (t["entry_time"] < b1)].copy()
        oos["config"] = best_key
        oos["block"] = str(b0.date())
        chosen.append(oos)
    df = pd.concat(chosen, ignore_index=True) if chosen else pd.DataFrame()
    return dedupe_overlaps(df), log


def dedupe_overlaps(df: pd.DataFrame) -> pd.DataFrame:
    """Enforce one position per pair across block/config switches (first signal wins)."""
    if not len(df):
        return df
    keep = []
    for _, g in df.sort_values(["pair", "entry_time"]).groupby("pair", sort=False):
        flat = pd.Timestamp.min.tz_localize("UTC")
        for i, row in g.iterrows():
            if row["entry_time"] >= flat:
                keep.append(i)
                flat = row["exit_time"]
    return df.loc[keep].sort_values("entry_time").reset_index(drop=True)


def regime_gate(cfg_trades: dict[str, pd.DataFrame], wf: pd.DataFrame, blks: list[tuple[pd.Timestamp, pd.Timestamp]],
                embargo_days: int, train_start: str, min_trades: int = 20) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """Keep OOS trades only in regimes where the block's selected config had >= min_trades and a positive
    mean in TRAINING (closed before block start - embargo)."""
    if not len(wf):
        return wf, []
    ts, emb = pd.Timestamp(train_start, tz="UTC"), pd.Timedelta(days=embargo_days)
    keep, log = [], []
    for b0, _ in blks:
        part = wf[wf["block"] == str(b0.date())]
        if not len(part):
            continue
        t = cfg_trades[part["config"].iloc[0]]
        tr = t[(t["entry_time"] >= ts) & (t["exit_time"] < b0 - emb)]
        stats = tr.groupby("gate")["r"].agg(["count", "mean"])
        allowed = sorted(stats[(stats["count"] >= min_trades) & (stats["mean"] > 0)].index)
        log.append({"block_start": str(b0.date()), "allowed_regimes": allowed})
        keep.append(part[part["gate"].isin(allowed)])
    return (pd.concat(keep, ignore_index=True) if keep else wf.iloc[:0]), log


# ----------------------------------------------------------------------------------------------- benchmarks
def random_benchmark(market: Market, oos: pd.DataFrame, cfg_lookup: dict[str, StrategyConfig],
                     cost: CostModel, draws: int, seed: int) -> np.ndarray:
    """Mean sized return of `draws` random-entry trade sets: same pair/block trade counts, same exit rules
    as the config that was active in that block. Tests whether the ENTRY rule adds value over chance."""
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
                s = signals(cfg_lookup[key], fr, market.tf)
                o_all = outcomes(fr["open"].to_numpy(float), fr["high"].to_numpy(float), fr["low"].to_numpy(float),
                                 fr["close"].to_numpy(float), s, np.flatnonzero(np.isfinite(s.stop)), cost)
                cache[ck] = o_all
            o_all = cache[ck]
            b0 = pd.Timestamp(blk, tz="UTC")
            b1 = b0 + pd.DateOffset(months=6)
            dates = fr["date"].dt.tz_localize(None).to_numpy()  # naive UTC datetime64
            sb = o_all.signal_bar
            lo, hi = b0.tz_localize(None).to_datetime64(), b1.tz_localize(None).to_datetime64()
            in_blk = np.flatnonzero((dates[sb] >= lo) & (dates[sb] < hi))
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
            got = np.asarray(got, dtype=np.int64)
            rs.append(sized_return(o_all.ret_net[got], o_all.stop[got], cost.per_side))
        means[d] = np.concatenate(rs).mean() if rs else np.nan
    return means


def buy_and_hold(data_dir: Path, pairs: list[str], start: str, end: str) -> dict[str, Any]:
    eqs = []
    for p in pairs:
        d = load_raw(p, "1d", data_dir)
        d = d[(d["date"] >= pd.Timestamp(start, tz="UTC")) & (d["date"] < pd.Timestamp(end, tz="UTC"))]
        eqs.append(d.set_index("date")["close"] / d["close"].iloc[0] * (1 - 0.0015))
    eq = sum(eqs) / len(eqs)
    peak = eq.cummax()
    daily = eq.pct_change().dropna()
    return {"net_return": float(eq.iloc[-1] - 1), "max_drawdown": float(((peak - eq) / peak).max()),
            "sharpe_daily_ann": float(daily.mean() / daily.std() * np.sqrt(365)), "trades": len(pairs)}


# ----------------------------------------------------------------------------------------------- evaluation
def daily_equity(trades: pd.DataFrame, start: str, end: str) -> pd.Series:
    idx = pd.date_range(pd.Timestamp(start, tz="UTC"), pd.Timestamp(end, tz="UTC"), freq="1D")
    if not len(trades):
        return pd.Series(1.0, index=idx)
    pnl = trades.groupby(trades["exit_time"].dt.floor("D"))["r"].apply(lambda x: float(np.prod(1 + x)))
    growth = pnl.reindex(idx, fill_value=1.0)
    return growth.cumprod()


def evaluate(trades: pd.DataFrame, start: str, end: str, cost: CostModel, boot: dict[str, Any]) -> dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {"trades": 0, "status_hint": "no trades"}
    t = trades.sort_values("exit_time")
    r = t["r"].to_numpy()
    wins, losses = r[r > 0], r[r <= 0]
    eq = daily_equity(t, start, end)
    dr = eq.pct_change().dropna()
    years = (pd.Timestamp(end) - pd.Timestamp(start)).days / 365.25
    net = float(eq.iloc[-1] - 1)
    dd = equity_drawdown(r)
    downside = np.sqrt(np.mean(np.minimum(dr.to_numpy(), 0) ** 2)) if len(dr) else 0
    stake = np.minimum(0.005 / (t["stop_frac"].to_numpy() + 2 * cost.per_side), 0.5)
    hold_days = (t["exit_time"] - t["entry_time"]).dt.total_seconds().sum() / 86400
    span_days = (pd.Timestamp(end) - pd.Timestamp(start)).days
    out = {
        "trades": n, "win_rate": float(len(wins) / n), "loss_rate": float(len(losses) / n),
        "avg_win": float(wins.mean()) if len(wins) else None, "avg_loss": float(losses.mean()) if len(losses) else None,
        "avg_win_ret": float(t.loc[t["r"] > 0, "ret_net"].mean()) if len(wins) else None,
        "avg_loss_ret": float(t.loc[t["r"] <= 0, "ret_net"].mean()) if len(losses) else None,
        "expectancy_r": float(r.mean()), "expectancy_ret_net": float(t["ret_net"].mean()),
        "total_net_profit": float(wins.sum()), "total_net_loss": float(losses.sum()),
        "profit_factor": profit_factor(r), "net_return": net,
        "annualized_return": float((1 + net) ** (1 / years) - 1) if years > 0 and net > -1 else None,
        "max_drawdown": dd,
        "sharpe_daily_ann": float(dr.mean() / dr.std() * np.sqrt(365)) if dr.std() > 0 else None,
        "sortino_daily_ann": float(dr.mean() / downside * np.sqrt(365)) if downside > 0 else None,
        "calmar": float(((1 + net) ** (1 / years) - 1) / dd) if dd > 0 and years > 0 and net > -1 else None,
        "exposure_pair_time": float(hold_days / (span_days * 2)) if span_days else None,
        "avg_capital_utilisation": float(np.mean(stake)),
        "trades_per_month": float(n / (span_days / 30.44)) if span_days else None,
        "cost_drag_equity": float(np.sum(stake * 2 * cost.per_side)),
        "max_consecutive_losses": max_consecutive_losses(r),
        "trade_sharpe": sharpe(r),
        "bootstrap": bootstrap_mean(r, boot["block"], boot["n"], boot["seed"]),
        "stress_2x_expectancy_r": float(sized_return(reprice(t, cost.scaled(2.0)), t["stop_frac"], cost.per_side * 2).mean()),
        "stress_slippage_expectancy_r": float(sized_return(
            reprice(t, CostModel(cost.per_side + 0.001, cost.stop_extra)), t["stop_frac"], cost.per_side + 0.001).mean()),
        "stress_stop_slip_expectancy_r": float(sized_return(
            reprice(t, CostModel(cost.per_side, 0.003)), t["stop_frac"], cost.per_side).mean()),
        "by_pair": {p: {"trades": int(len(g)), "expectancy_r": float(g["r"].mean())} for p, g in t.groupby("pair")},
        "by_gate_regime": {k: {"trades": int(len(g)), "expectancy_r": float(g["r"].mean()),
                               "expectancy_ret_net": float(g["ret_net"].mean())} for k, g in t.groupby("gate")},
        "by_vol_regime": {k: {"trades": int(len(g)), "expectancy_r": float(g["r"].mean())} for k, g in t.groupby("vol")},
        "by_strength": {k: {"trades": int(len(g)), "expectancy_r": float(g["r"].mean())} for k, g in t.groupby("strength")},
        "by_block": {k: {"trades": int(len(g)), "net": float(np.prod(1 + g["r"]) - 1)} for k, g in t.groupby("block")} if "block" in t else {},
        "by_year": {int(k): {"trades": int(len(g)), "net": float(np.prod(1 + g["r"]) - 1)} for k, g in t.groupby(t["exit_time"].dt.year)},
        "exit_reasons": t["reason"].value_counts().to_dict(),
    }
    return out


# ----------------------------------------------------------------------------------------------- portfolio
def portfolio_sim(trades: pd.DataFrame, balance: float, cost: CostModel, *, min_notional: float = 5.0,
                  lot_step: dict[str, float] | None = None, risk: float = 0.005, max_open_risk: float = 0.01,
                  max_positions: int = 2, max_exposure: float = 0.5, daily_loss: float = 0.02,
                  consec_losses: int = 3, cooldown_h: int = 24, dd_halt: float | None = 0.10) -> dict[str, Any]:
    """Deployable account simulation: risk sizing, lot rounding (down), exchange minimum (skip), open-risk
    and position caps, daily loss limit, loss-streak cooldown and optional permanent drawdown halt."""
    lot_step = lot_step or {"BTC/USDT": 1e-5, "ETH/USDT": 1e-4}
    ev = []
    for i, t in trades.reset_index(drop=True).iterrows():
        ev.append((t["entry_time"], 1, i))
        ev.append((t["exit_time"], 0, i))
    ev.sort(key=lambda x: (x[0], x[1]))
    tt = trades.reset_index(drop=True)
    cash, open_pos = balance, {}
    peak, max_dd, halted = balance, 0.0, False
    day, day_start, streak, cooldown_until = None, balance, 0, None
    skipped: dict[str, int] = {}
    taken, fees, curve = 0, 0.0, []

    def equity() -> float:
        return cash + sum(p["stake"] for p in open_pos.values())

    for ts, kind, i in ev:
        t = tt.loc[i]
        d = ts.date()
        if d != day:
            day, day_start = d, equity()
        if kind == 0:
            if i not in open_pos:
                continue
            p = open_pos.pop(i)
            proceeds = p["stake"] * (1 + t["ret_net"])
            fees += p["stake"] * cost.per_side + p["stake"] * (1 + t["ret_net"]) * cost.per_side
            cash += proceeds
            streak = streak + 1 if t["ret_net"] <= 0 else 0
            if streak >= consec_losses:
                cooldown_until, streak = ts + pd.Timedelta(hours=cooldown_h), 0
            eq = equity()
            peak = max(peak, eq)
            max_dd = max(max_dd, (peak - eq) / peak)
            if dd_halt is not None and (peak - eq) / peak >= dd_halt:
                halted = True
            curve.append((ts, eq))
            continue
        eq = equity()
        reason = None
        if halted:
            reason = "drawdown_halt"
        elif cooldown_until is not None and ts < cooldown_until:
            reason = "cooldown"
        elif (day_start - eq) / day_start >= daily_loss:
            reason = "daily_loss"
        elif len(open_pos) >= max_positions:
            reason = "max_positions"
        elif any(tt.loc[j, "pair"] == t["pair"] for j in open_pos):
            reason = "pair_busy"
        if reason is None:
            loss_frac = t["stop_frac"] + 2 * cost.per_side
            open_risk = sum(p["risk"] for p in open_pos.values())
            budget = min(eq * risk, eq * max_open_risk - open_risk)
            stake = min(budget / loss_frac, eq * max_exposure, cash * 0.99)
            step = lot_step.get(t["pair"], 1e-5)
            amount = np.floor(stake / t["entry_px"] / step) * step
            stake = amount * t["entry_px"]
            if budget <= 0:
                reason = "open_risk_cap"
            elif stake < min_notional or amount <= 0:
                reason = "below_min_notional"
            else:
                open_pos[i] = {"stake": stake, "risk": stake * loss_frac}
                cash -= stake
                taken += 1
        if reason:
            skipped[reason] = skipped.get(reason, 0) + 1
    final = equity()
    return {"start_balance": balance, "final_equity": final, "net_return": final / balance - 1, "trades_taken": taken,
            "trades_offered": len(tt), "skipped": skipped, "max_drawdown_realised": max_dd, "fees_paid": fees,
            "halted": halted}


def save_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=str))


def now() -> str:
    return datetime.now(UTC).isoformat()
