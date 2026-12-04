#!/usr/bin/env python3
"""V5 statistical power review (READ-ONLY: no optimisation, no new strategy evaluation, no holdout data).

Uses only existing development-period outputs:
  * BO_V3@4h walk-forward OOS trades (user_data/research_cache/v3/trades/BO_V3@4h.parquet, 2019-01 -> 2025-06)
  * the registered DSR trial list (V2 configs/candidates + V3 grid, >= 30 trades) via scripts/research_v3.py
  * BTC/ETH 4h candles strictly before the holdout start (2025-06-01) for the cross-pair correlation
and Monte Carlo simulations of FUTURE trade sequences drawn from those trades (scenarios, not results).

  PYTHONPATH=backend .venv/bin/python scripts/v5_power_review.py   -> reports/research_v5/power_review.json
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from statistics import NormalDist
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

OUT = ROOT / "reports" / "research_v5"
DEV_END = pd.Timestamp("2025-06-01", tz="UTC")
RATE = 2.18  # expected trades/month for EXP_BO4H_V3_v1 (reports/research_v4/time_to_evidence.json)
ALPHA = 0.01
SEED = 5
N = NormalDist()


def cbb(x: np.ndarray, n: int, paths: int, block: int, rng: np.random.Generator) -> np.ndarray:
    """Circular block bootstrap paths of length n (keeps serial dependence and fat tails)."""
    m = len(x)
    nb = int(np.ceil(n / block))
    starts = rng.integers(0, m, size=(paths, nb))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]) % m
    return x[idx.reshape(paths, -1)[:, :n]]


def acf1(x: np.ndarray) -> float:
    x = x - x.mean()
    return float(np.dot(x[:-1], x[1:]) / np.dot(x, x))


def max_dd(r: np.ndarray) -> np.ndarray:
    """r: (paths, n) per-trade equity returns -> max drawdown per path (compounded)."""
    eq = np.cumprod(1 + r, axis=1)
    peak = np.maximum.accumulate(np.concatenate([np.ones((r.shape[0], 1)), eq], axis=1), axis=1)[:, 1:]
    return np.max(1 - eq / peak, axis=1)


def basic(r: np.ndarray) -> dict[str, Any]:
    rho = acf1(r)
    n = len(r)
    wins, losses = r[r > 0], r[r <= 0]
    s = pd.Series(r)
    return {"trades": n, "mean_r": float(r.mean()), "sd_r": float(r.std(ddof=1)), "per_trade_sharpe": float(r.mean() / r.std(ddof=1)),
            "win_rate": float((r > 0).mean()), "profit_factor": float(wins.sum() / -losses.sum()),
            "skew": float(s.skew()), "excess_kurtosis": float(s.kurt()), "lag1_autocorr": rho,
            "effective_n_ar1": float(n * (1 - rho) / (1 + rho)),
            "median_r": float(np.median(r)), "p95_r": float(np.percentile(r, 95)), "max_r": float(r.max()), "min_r": float(r.min())}


def cross_pair(t: pd.DataFrame) -> dict[str, Any]:
    out: dict[str, Any] = {}
    closes = {}
    for pair in ("BTC_USDT", "ETH_USDT"):
        d = pd.read_feather(ROOT / "user_data" / "data" / "binance" / f"{pair}-4h.feather", columns=["date", "close"])
        d = d[(d["date"] >= pd.Timestamp("2019-01-01", tz="UTC")) & (d["date"] < DEV_END)]
        closes[pair] = d.set_index("date")["close"]
    lr = np.log(pd.DataFrame(closes)).diff().dropna()
    out["btc_eth_4h_return_corr_2019_2025"] = float(lr.corr().iloc[0, 1])
    # trades whose holding windows overlap a trade on the other pair
    b, e = t[t["pair"] == "BTC/USDT"], t[t["pair"] == "ETH/USDT"]
    pairs = []
    for _, x in b.iterrows():
        o = e[(e["entry_time"] < x["exit_time"]) & (e["exit_time"] > x["entry_time"])]
        for _, y in o.iterrows():
            pairs.append((x["r"], y["r"]))
    ov = np.array(pairs)
    out["overlapping_btc_eth_trade_pairs"] = len(pairs)
    out["share_of_trades_overlapping_other_pair"] = float(
        (sum(((e["entry_time"] < x["exit_time"]) & (e["exit_time"] > x["entry_time"])).any() for _, x in b.iterrows())
         + sum(((b["entry_time"] < y["exit_time"]) & (b["exit_time"] > y["entry_time"])).any() for _, y in e.iterrows())) / len(t))
    out["corr_of_overlapping_trade_returns"] = float(np.corrcoef(ov[:, 0], ov[:, 1])[0, 1]) if len(ov) > 3 else None
    # clusters: trades linked by time overlap (any pair) count as one 'bet'
    tt = t.sort_values("entry_time")
    clusters, cur_end = 0, None
    for _, x in tt.iterrows():
        if cur_end is None or x["entry_time"] >= cur_end:
            clusters += 1
            cur_end = x["exit_time"]
        else:
            cur_end = max(cur_end, x["exit_time"])
    out["independent_time_clusters"] = clusters
    return out


def uncertainty(r: np.ndarray, rng: np.random.Generator) -> dict[str, Any]:
    paths = cbb(r, len(r), 10000, 5, rng)
    m = paths.mean(axis=1)
    wins = np.where(paths > 0, paths, 0).sum(axis=1)
    loss = -np.where(paths <= 0, paths, 0).sum(axis=1)
    pf = wins / np.maximum(loss, 1e-12)
    dd = max_dd(paths)
    yearly_trades = RATE * 12
    one_year = cbb(r, int(round(yearly_trades)), 10000, 5, rng)
    ann = np.prod(1 + one_year, axis=1) - 1
    q = lambda v, p: float(np.percentile(v, p))  # noqa: E731
    return {"mean_r_95ci": [q(m, 2.5), q(m, 97.5)], "prob_mean_r_le_0": float((m <= 0).mean()),
            "profit_factor_95ci": [q(pf, 2.5), q(pf, 97.5)],
            "max_drawdown_143_trades_percentiles": {"p50": q(dd, 50), "p90": q(dd, 90), "p95": q(dd, 95), "p99": q(dd, 99)},
            "historical_max_drawdown_note": "historical 3.6-3.7% is roughly the median of resampled paths, not a worst case",
            "one_year_return_if_history_repeats": {"trades_per_year": yearly_trades, "p5": q(ann, 5), "p50": q(ann, 50), "p95": q(ann, 95),
                                                   "prob_negative_year": float((ann < 0).mean())},
            "note": "block bootstrap (block 5) of the 143 development trades; assumes the future resembles 2019-2025, which is not known"}


def concentration(r: np.ndarray, rng: np.random.Generator) -> dict[str, Any]:
    s = np.sort(r)[::-1]
    out: dict[str, Any] = {}
    for k in (1, 3, 5, 10):
        rest = s[k:]
        out[f"without_top_{k}"] = {"mean_r": float(rest.mean()),
                                   "profit_factor": float(rest[rest > 0].sum() / -rest[rest <= 0].sum())}
    k = 0
    while k < len(s) and s[k:].mean() > 0:
        k += 1
    out["top_trades_to_remove_for_zero_expectancy"] = k
    big = np.percentile(r, 95)
    out["big_win_threshold_r"] = float(big)
    out["big_wins_per_year_expected"] = float((r >= big).mean() * RATE * 12)
    sims = cbb(r, int(RATE * 3), 20000, 5, rng)
    out["prob_no_big_win_in_90_days"] = float(((sims >= big).sum(axis=1) == 0).mean())
    out["share_of_net_from_top_5"] = float(s[:5].sum() / r.sum())
    return out


def shrinkage(sr_obs: float, n_eff: float) -> dict[str, Any]:
    import research_v3 as R3

    srs, ns, _ = R3.v2_trials()
    res = json.loads((ROOT / "reports" / "research_v3" / "research_side.json").read_text())
    for rr in res.values():
        for c in rr.get("config_stats", []):
            if c.get("trade_sharpe") is not None and (c.get("trades") or 0) >= R3.MIN_TRIAL_TRADES:
                srs.append(c["trade_sharpe"])
                ns.append(c["trades"])
    srs_a, ns_a = np.array(srs, float), np.array(ns, float)
    mu = float(srs_a.mean())
    tau2 = max(float(srs_a.var(ddof=1) - np.mean(1 / ns_a)), 0.0)
    w = tau2 / (tau2 + 1 / n_eff)
    post_mean = mu + w * (sr_obs - mu)
    post_sd = float(np.sqrt(w / n_eff))
    return {"trials_in_dispersion": len(srs), "trial_sr_mean": mu, "true_sr_dispersion_tau": float(np.sqrt(tau2)),
            "shrinkage_weight": w, "posterior_mean_sr": post_mean, "posterior_sd_sr": post_sd,
            "posterior_prob_sr_gt_0": 1 - N.cdf((0 - post_mean) / post_sd) if post_sd > 0 else None,
            "method": "normal-normal empirical Bayes over the 215 registered trials (>= 30 trades); prior centred on the trial "
                      "mean, de-noised dispersion. It ignores that BO_V3@4h was SELECTED as the best of a family "
                      "(winner's curse), so it is still optimistic."}


def nw_z(x: np.ndarray, lag: int = 3) -> np.ndarray:
    """Vectorised Newey-West z statistic of the mean for each row of x."""
    n = x.shape[1]
    d = x - x.mean(axis=1, keepdims=True)
    v = (d * d).mean(axis=1)
    for k in range(1, lag + 1):
        v += 2 * (1 - k / (lag + 1)) * (d[:, k:] * d[:, :-k]).mean(axis=1) * (n - k) / n
    return x.mean(axis=1) / np.sqrt(np.maximum(v, 1e-18) / n)


def obf_constant(looks: list[int], alpha: float, rng: np.random.Generator) -> float:
    """One-sided O'Brien-Fleming boundary z_k = C * sqrt(K_max / n_k), C calibrated by simulation of Gaussian sums."""
    k = np.array(looks)
    z = rng.standard_normal((200000, looks[-1])).cumsum(axis=1)[:, k - 1] / np.sqrt(k)
    lo, hi = 1.5, 5.0
    for _ in range(40):
        c = (lo + hi) / 2
        rej = (z >= c * np.sqrt(looks[-1] / k)).any(axis=1).mean()
        lo, hi = (c, hi) if rej > alpha else (lo, c)
    return hi


def sequential_sim(r: np.ndarray, rng: np.random.Generator) -> dict[str, Any]:
    nmax = 1200
    paths = 4000
    base = cbb(r - r.mean(), nmax, paths, 5, rng)  # zero-mean, same shape and dependence
    mu_hist = r.mean()
    looks = [50, 100, 150, 200]
    c_obf = obf_constant(looks, ALPHA, rng)
    sd = r.std(ddof=1)
    tau = mu_hist  # mixture scale tuned to the historical effect
    scen = {"historical edge (mean as 2019-2025)": mu_hist, "half the historical edge": mu_hist / 2,
            "quarter edge": mu_hist / 4, "no edge (type I check)": 0.0}
    out: dict[str, Any] = {"alpha": ALPHA, "obf_constant": c_obf, "looks": looks, "scenarios": {}}
    for name, mu in scen.items():
        x = base + mu
        res: dict[str, Any] = {}
        z200 = nw_z(x[:, :200])
        res["fixed_200_trades_power"] = float((z200 >= N.inv_cdf(1 - ALPHA)).mean())
        zl = np.stack([nw_z(x[:, :n]) for n in looks], axis=1)
        rej = zl >= c_obf * np.sqrt(looks[-1] / np.array(looks))
        any_rej = rej.any(axis=1)
        first = np.where(any_rej, np.array(looks)[rej.argmax(axis=1)], looks[-1])
        res["group_sequential_obf_power"] = float(any_rej.mean())
        res["group_sequential_expected_trades"] = float(first.mean())
        # normal-mixture anytime-valid test (mSPRT), sd estimated from the data seen so far (approx.)
        cs = np.cumsum(x, axis=1)
        n = np.arange(1, nmax + 1)
        csq = np.cumsum(x * x, axis=1)
        s2 = np.maximum((csq - cs**2 / n) / np.maximum(n - 1, 1), (0.5 * sd) ** 2)
        xbar = cs / n
        lam = np.sqrt(s2 / (s2 + n * tau**2)) * np.exp((n**2 * tau**2 * xbar**2) / (2 * s2 * (s2 + n * tau**2)))
        hit = (lam >= 1 / ALPHA) & (xbar > 0) & (n >= 30)
        hit_any = hit.any(axis=1)
        stop = np.where(hit_any, hit.argmax(axis=1) + 1, nmax)
        res["anytime_valid_msprt_power_within_1200_trades"] = float(hit_any.mean())
        res["anytime_valid_median_trades_to_reject"] = float(np.median(stop[hit_any])) if hit_any.any() else None
        for lab, k in (("90_days", int(RATE * 3)), ("1_year", int(RATE * 12)), ("2_years", int(RATE * 24))):
            res[f"prob_negative_after_{lab}"] = float((x[:, :k].sum(axis=1) < 0).mean())
        out["scenarios"][name] = res
        res["years_for_200_trades"] = 200 / RATE / 12
        if res.get("anytime_valid_median_trades_to_reject"):
            res["anytime_valid_median_years"] = res["anytime_valid_median_trades_to_reject"] / RATE / 12
        res["group_sequential_expected_years"] = res["group_sequential_expected_trades"] / RATE / 12
    return out


def power_table(sr: float, rho: float) -> dict[str, Any]:
    z = N.inv_cdf(1 - ALPHA) + N.inv_cdf(0.8)
    infl = (1 + rho) / (1 - rho)
    rows = {}
    for lab, s in (("historical 0.272", sr), ("0.20", 0.20), ("half 0.136", sr / 2), ("0.10", 0.10)):
        n = int(np.ceil((z / s) ** 2 * infl))
        rows[lab] = {"trades_needed_80pct_power": n, "years_at_2.18_per_month": round(n / RATE / 12, 1)}
    mde = {str(n): (z / np.sqrt(n / infl)) for n in (100, 200, 400, 1000)}
    return {"alpha_one_sided": ALPHA, "power": 0.8, "autocorr_inflation": infl, "by_true_sharpe": rows,
            "min_detectable_per_trade_sharpe_at_n": mde}


def main() -> int:
    rng = np.random.default_rng(SEED)
    t = pd.read_parquet(ROOT / "user_data" / "research_cache" / "v3" / "trades" / "BO_V3@4h.parquet")
    t = t[t["exit_time"] < DEV_END].sort_values("entry_time").reset_index(drop=True)
    r = t["r"].to_numpy(float)
    b = basic(r)
    years = t.groupby(t["entry_time"].dt.year)["r"].agg(["count", "mean", "sum"])
    out = {"generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
           "scope": "BO_V3@4h development walk-forward trades 2019-01 -> 2025-06 (read-only); r = net return as a fraction of "
                    "equity per trade at 0.5% risk sizing",
           "basic": b, "by_year": {int(k): {"trades": int(v["count"]), "mean_r": float(v["mean"]), "net_r": float(v["sum"])}
                                   for k, v in years.iterrows()},
           "cross_pair": cross_pair(t), "uncertainty": uncertainty(r, rng), "concentration": concentration(r, rng),
           "shrinkage": shrinkage(b["per_trade_sharpe"], b["effective_n_ar1"]),
           "power": power_table(b["per_trade_sharpe"], b["lag1_autocorr"]),
           "sequential": sequential_sim(r, rng)}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "power_review.json").write_text(json.dumps(out, indent=2, default=float) + "\n")
    print(json.dumps(out, indent=1, default=float))
    return 0


if __name__ == "__main__":
    sys.exit(main())
