#!/usr/bin/env python3
"""V6 cross-market evaluation of the FROZEN BO_V3@4h rule - protocol config/cross_market_v6.json (pre-registered a54bf77).

Stages (checkpointed; each writes its output and can be re-run safely):
  download     public data.binance.vision monthly klines, months 2018-01..2025-05 ONLY (no holdout-period candle is fetched)
  eligibility  coverage + liquidity per candidate (no strategy computation) -> reports/research_v6/eligibility.json
  research     ONE run of the frozen rule (research simulator) on eligible assets -> reports/research_v6/research.json
  report       CROSS_MARKET_RESULTS.json + CROSS_MARKET_VALIDATION.md (adds the Freqtrade path if present)

  PYTHONPATH=backend .venv/bin/python scripts/v6_cross_market.py download|eligibility|research|report
"""

from __future__ import annotations

import io
import json
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

PROTO = json.loads((ROOT / "config" / "cross_market_v6.json").read_text())
DATA = ROOT / "user_data" / "data_xmarket" / "binance"
RAW = ROOT / "user_data" / "data_xmarket" / "raw"
OUT = ROOT / "reports" / "research_v6"
START, END = PROTO["window"]["start"], PROTO["window"]["end_exclusive"]
MONTHS = pd.period_range("2018-01", "2025-05", freq="M")
URL = "https://data.binance.vision/data/spot/monthly/klines/{s}/{tf}/{s}-{tf}-{y}-{m:02d}.zip"
COLS = ["open_time", "open", "high", "low", "close", "volume", "close_time", "quote_volume", "trades", "tb_base", "tb_quote", "ignore"]


def pair_of(asset: str) -> str:
    return f"{asset}/USDT"


def fetch_month(sym: str, tf: str, p: pd.Period) -> tuple[str, int]:
    dst = RAW / sym / tf / f"{p.year}-{p.month:02d}.csv"
    if dst.exists() or (dst.with_suffix(".missing")).exists():
        return str(dst), 0
    dst.parent.mkdir(parents=True, exist_ok=True)
    r = requests.get(URL.format(s=sym, tf=tf, y=p.year, m=p.month), timeout=60)
    if r.status_code == 404:
        dst.with_suffix(".missing").touch()
        return str(dst), 404
    r.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        dst.write_bytes(z.read(z.namelist()[0]))
    return str(dst), 200


def build_feather(sym: str, asset: str, tf: str) -> int:
    frames = []
    for f in sorted((RAW / sym / tf).glob("*.csv")):
        d = pd.read_csv(f, header=None, names=COLS)
        if not str(d.iloc[0, 0]).isdigit():  # some files carry a header row
            d = d.iloc[1:]
        t = pd.to_numeric(d["open_time"])
        t = np.where(t > 1e14, t // 1000, t)  # Binance switched to microseconds in 2025
        frames.append(pd.DataFrame({"date": pd.to_datetime(t, unit="ms", utc=True),
                                    **{c: pd.to_numeric(d[c]) for c in ("open", "high", "low", "close", "volume", "quote_volume")}}))
    if not frames:
        return 0
    df = pd.concat(frames).sort_values("date").drop_duplicates("date")
    df = df[df["date"] < pd.Timestamp(END, tz="UTC")].reset_index(drop=True)  # belt and braces: nothing >= window end
    DATA.mkdir(parents=True, exist_ok=True)
    df.to_feather(DATA / f"{asset}_USDT-{tf}.feather")
    return len(df)


def cmd_download() -> None:
    syms = PROTO["universe"]["binance_symbol"]
    jobs = [(s, tf, p) for s in syms.values() for tf in ("4h", "1d") for p in MONTHS]
    with ThreadPoolExecutor(8) as pool:
        codes = list(pool.map(lambda a: fetch_month(*a)[1], jobs))
    print(f"months fetched: {sum(c == 200 for c in codes)}, not listed (404): {sum(c == 404 for c in codes)}, cached: {sum(c == 0 for c in codes)}")
    for asset, sym in syms.items():
        print(asset, {tf: build_feather(sym, asset, tf) for tf in ("4h", "1d")})
    src = ROOT / "user_data" / "data" / "binance"
    for tf in ("4h", "1d"):  # BTC context (truncated at the window end by the engine and here)
        b = pd.read_feather(src / f"BTC_USDT-{tf}.feather")
        b = b[pd.to_datetime(b["date"], utc=True) < pd.Timestamp(END, tz="UTC")].reset_index(drop=True)
        b.to_feather(DATA / f"BTC_USDT-{tf}.feather")


def cmd_eligibility() -> dict[str, Any]:
    res: dict[str, Any] = {"generated_at": datetime.now(UTC).isoformat(timespec="seconds"), "assets": {}}
    w0, w1 = pd.Timestamp(START, tz="UTC"), pd.Timestamp(END, tz="UTC")
    for asset in PROTO["universe"]["candidates"]:
        f4, f1 = DATA / f"{asset}_USDT-4h.feather", DATA / f"{asset}_USDT-1d.feather"
        if not f4.exists():
            res["assets"][asset] = {"eligible": False, "reason": "no Binance USDT data"}
            continue
        d = pd.read_feather(f4)
        d = d[(d["date"] >= w0) & (d["date"] < w1)]
        gaps = d["date"].diff().dt.total_seconds().fillna(0) / 86400
        seg = (gaps > 7).cumsum()
        longest = d.groupby(seg)["date"].agg(lambda x: (x.max() - x.min()).days).max() if len(d) else 0
        dd = pd.read_feather(f1)
        dd = dd[(dd["date"] >= w0) & (dd["date"] < w1)]
        med_qv = float(dd["quote_volume"].median()) if len(dd) else 0.0
        months = longest / 30.4375
        ok = months >= 36 and med_qv >= 5_000_000
        res["assets"][asset] = {"eligible": bool(ok), "first": str(d["date"].min()) if len(d) else None,
                                "last": str(d["date"].max()) if len(d) else None, "longest_continuous_months": round(months, 1),
                                "median_daily_quote_volume_usdt": round(med_qv), "gaps_over_7d": int((gaps > 7).sum()),
                                "reason": None if ok else ("< 36 months of continuous data" if months < 36 else "median daily volume < 5M USDT")}
    res["eligible"] = [a for a, v in res["assets"].items() if v["eligible"]]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "eligibility.json").write_text(json.dumps(res, indent=2) + "\n")
    return res


# ---------------------------------------------------------------------------------------------- research (ONE run)
def _cfg() -> Any:
    from trademind.research_v3.strategies_v3 import grid_v3

    p = PROTO["strategy"]["params"]
    key = "C3_breakout|" + ",".join(f"{k}={v}" for k, v in p.items())
    cfg = next(c for c in grid_v3() if c.key == key)
    return cfg, key


def _cost(mult: float = 1.0) -> Any:
    from trademind.research.simulator import CostModel

    c = PROTO["execution"]["costs"]
    return CostModel(per_side=c["fee_per_side"] + c["half_spread"] + c["slippage_per_side"], stop_extra=c["stop_extra_slippage"]).scaled(mult)


def _window(t: pd.DataFrame) -> pd.DataFrame:
    if not len(t):
        return t
    return t[(t["entry_time"] >= pd.Timestamp(START, tz="UTC")) & (t["exit_time"] < pd.Timestamp(END, tz="UTC"))].reset_index(drop=True)


def stats(r: np.ndarray) -> dict[str, Any]:
    r = np.asarray(r, float)
    n = len(r)
    if n == 0:
        return {"trades": 0}
    w, lo = r[r > 0], r[r <= 0]
    eq = np.cumprod(1 + r)
    dd = float(np.max(1 - eq / np.maximum.accumulate(np.concatenate([[1.0], eq]))[1:]))
    sd = float(r.std(ddof=1)) if n > 1 else 0.0
    return {"trades": n, "wins": int(len(w)), "losses": int(len(lo)), "win_rate": float(len(w) / n),
            "profit_factor": float(w.sum() / -lo.sum()) if lo.sum() < 0 else None,
            "avg_win_r": float(w.mean()) if len(w) else None, "avg_loss_r": float(lo.mean()) if len(lo) else None,
            "mean_r": float(r.mean()), "sum_r": float(r.sum()), "compounded_return": float(eq[-1] - 1),
            "max_drawdown": dd, "per_trade_sharpe": float(r.mean() / sd) if sd > 0 else None}


def month_block_bootstrap(t: pd.DataFrame, draws: int = 10000, seed: int = 41) -> dict[str, Any]:
    """Resample calendar months (all trades entered in a month move together): keeps cross-asset dependence."""
    rng = np.random.default_rng(seed)
    months = pd.period_range(START, pd.Timestamp(END) - pd.Timedelta(days=1), freq="M")
    key = t["entry_time"].dt.tz_localize(None).dt.to_period("M")
    obs = float(t["r"].mean())
    sums = np.array([t.loc[key == m, "r"].sum() for m in months])
    cnts = np.array([(key == m).sum() for m in months])
    cen = np.array([(t.loc[key == m, "r"] - obs).sum() for m in months])
    idx = rng.integers(0, len(months), size=(draws, len(months)))
    n = cnts[idx].sum(axis=1)
    boot = sums[idx].sum(axis=1) / np.maximum(n, 1)
    null = cen[idx].sum(axis=1) / np.maximum(n, 1)
    return {"mean_r": obs, "ci95": [float(np.percentile(boot, 2.5)), float(np.percentile(boot, 97.5))],
            "p_value_one_sided": float((1 + np.sum(null >= obs)) / (draws + 1)), "draws": draws, "seed": seed,
            "months": len(months), "months_with_trades": int((cnts > 0).sum())}


def psr(r: np.ndarray, sr0: float) -> float:
    from statistics import NormalDist

    s = pd.Series(r)
    sr, n, g3, g4 = s.mean() / s.std(ddof=1), len(s), s.skew(), s.kurt() + 3
    den = np.sqrt(max(1e-12, 1 - g3 * sr + (g4 - 1) / 4 * sr**2))
    return float(NormalDist().cdf((sr - sr0) * np.sqrt(n - 1) / den))


def clusters(t: pd.DataFrame) -> int:
    n, end = 0, None
    for _, x in t.sort_values("entry_time").iterrows():
        if end is None or x["entry_time"] >= end:
            n, end = n + 1, x["exit_time"]
        else:
            end = max(end, x["exit_time"])
    return n


def cmd_research() -> dict[str, Any]:
    from trademind.research import engine as E
    from trademind.research_v3 import engine_v3 as V

    out_f = OUT / "research.json"
    if out_f.exists():
        raise SystemExit("research.json exists: the protocol allows ONE run (delete only to fix a logged, verified defect)")
    elig = json.loads((OUT / "eligibility.json").read_text())["eligible"]
    cfg, key = _cfg()
    res: dict[str, Any] = {"generated_at": datetime.now(UTC).isoformat(timespec="seconds"), "protocol": PROTO["protocol_version"],
                           "strategy_key": key, "frozen_hash": PROTO["strategy"]["frozen_hash"], "assets": elig}
    # Harness check: the same code on the ORIGINAL BTC/ETH development data must reproduce the stored V3 config stats.
    dev = E.build_market("4h", ["BTC/USDT", "ETH/USDT"], ROOT / "user_data" / "data" / "binance", end=END)
    td_all = V.config_trades_v3(cfg, dev, _cost(), key)
    td = _window(td_all)
    td18 = td_all[td_all["exit_time"] < pd.Timestamp(END, tz="UTC")]
    stored = next((c for c in json.loads((ROOT / "reports" / "research_v3" / "research_side.json").read_text())["BO_V3@4h"]["config_stats"]
                   if c.get("key") == key or c.get("config") == key), None)
    res["harness_check"] = {"btc_eth_fixed_config_trades": len(td), "btc_eth_fixed_config_mean_r": float(td["r"].mean()) if len(td) else None,
                            "btc_eth_fixed_config_trades_incl_2018": len(td18), "btc_eth_fixed_config_mean_r_incl_2018": float(td18["r"].mean()),
                            "stored_v3_config_stats": {k: stored.get(k) for k in ("trades", "expectancy_r", "trade_sharpe", "profit_factor") if k in stored} if stored else None,
                            "note": "development data already used in V3; reproduces known numbers only (no new information)"}
    m = E.build_market("4h", [pair_of(a) for a in elig], DATA, end=END)
    per: dict[str, pd.DataFrame] = {}
    for mult in (1.0, 2.0, 3.0):
        t = _window(V.config_trades_v3(cfg, m, _cost(mult), key))
        per[str(mult)] = t
    t = per["1.0"]
    t["asset"] = t["pair"].str.split("/").str[0]
    res["pooled"] = stats(t["r"].to_numpy())
    res["test"] = month_block_bootstrap(t)
    res["cost_sensitivity"] = {f"{k}x": stats(v["r"].to_numpy()) for k, v in per.items()}
    res["by_asset"] = {a: stats(g["r"].to_numpy()) for a, g in t.groupby("asset")}
    for a in elig:
        res["by_asset"].setdefault(a, {"trades": 0})
    res["by_year"] = {int(y): stats(g["r"].to_numpy()) for y, g in t.groupby(t["entry_time"].dt.year)}
    res["by_regime"] = {str(k): stats(g["r"].to_numpy()) for k, g in t.groupby("gate")} if "gate" in t else {}
    s = np.sort(t["r"].to_numpy())[::-1]
    net = float(t["r"].sum())
    pos_net = {a: float(g["r"].sum()) for a, g in t.groupby("asset")}
    res["concentration"] = {"top5_share_of_net": float(s[:5].sum() / net) if net > 0 else None,
                            "top10_share_of_net": float(s[:10].sum() / net) if net > 0 else None,
                            "max_asset_share_of_net": (max(pos_net.values()) / net) if net > 0 else None,
                            "asset_net_r": pos_net,
                            "assets_positive": sum(v > 0 for v in pos_net.values()), "assets_total": len(elig)}
    nclu = clusters(t)
    res["effective_sample"] = {"trades": len(t), "time_clusters": nclu,
                               "design_effect": float(len(t) / nclu) if nclu else None}
    res["psr_vs_0"] = psr(t["r"].to_numpy(), 0.0)
    res["dsr_vs_registered_sr0_0.528_N302"] = psr(t["r"].to_numpy(), 0.5284662394172646)
    # Portfolio (pre-registered combine rule, asset order as in the protocol file)
    order = [a for a in PROTO["universe"]["candidates"] if a in elig]
    port = V.combine_portfolio([(a, t[t["asset"] == a]) for a in order], 2, 0.005, 0.01)
    years = (pd.Timestamp(END) - pd.Timestamp(START)).days / 365.25
    ps = stats(port["r"].to_numpy()) if len(port) else {"trades": 0}
    if len(port):
        daily = port.groupby(port["exit_time"].dt.floor("D"))["r"].sum()
        idx = pd.date_range(pd.Timestamp(START, tz="UTC"), pd.Timestamp(END, tz="UTC") - pd.Timedelta(days=1), freq="D")
        dr = daily.reindex(idx, fill_value=0.0)
        ps["annualized_return"] = float((1 + ps["compounded_return"]) ** (1 / years) - 1)
        ps["daily_sharpe_annualized"] = float(dr.mean() / dr.std(ddof=1) * np.sqrt(365)) if dr.std(ddof=1) > 0 else None
        ps["exposure_note"] = "booked on exit day; 0.5% risk per trade, <= 2 positions, <= 1% open risk"
    res["portfolio"] = ps
    # Benchmarks
    bh = {}
    for a in elig:
        d = pd.read_feather(DATA / f"{a}_USDT-1d.feather")
        d = d[(d["date"] >= pd.Timestamp(START, tz="UTC")) & (d["date"] < pd.Timestamp(END, tz="UTC"))]
        c = d["close"].to_numpy()
        bh[a] = {"return": float(c[-1] / c[0] - 1), "max_drawdown": float(np.max(1 - c / np.maximum.accumulate(c))),
                 "from": str(d["date"].iloc[0])[:10], "to": str(d["date"].iloc[-1])[:10]}
    res["benchmarks"] = {"cash": 0.0, "buy_and_hold": bh,
                         "equal_weight_buy_and_hold_mean_return": float(np.mean([v["return"] for v in bh.values()]))}
    tb = t.copy()
    tb["block"] = [f"{x.year}-{'01' if x.month <= 6 else '07'}-01" for x in tb["entry_time"]]
    tb["config"] = key
    rnd = V.random_benchmark_v3(m, tb, {key: cfg}, _cost(), 200, 41)
    res["random_entry_benchmark"] = {"draws": int(len(rnd)), "mean_r_random_mean": float(np.mean(rnd)) if len(rnd) else None,
                                     "p_strategy_beats_random": float((1 + np.sum(rnd >= t["r"].mean())) / (len(rnd) + 1)) if len(rnd) else None}
    res["trades_file"] = "reports/research_v6/trades.csv"
    t[["asset", "entry_time", "exit_time", "reason", "ret_net", "stop_frac", "r", "gate"]].to_csv(OUT / "trades.csv", index=False)
    out_f.write_text(json.dumps(res, indent=2, default=str) + "\n")
    return res


def classify(r: dict[str, Any], ft: dict[str, Any] | None) -> dict[str, Any]:
    """Apply the PRE-REGISTERED acceptance rules (config/cross_market_v6.json) mechanically."""
    pooled, c = r["pooled"], r["concentration"]
    crit = {
        "bootstrap p <= 0.01": r["test"]["p_value_one_sided"] <= 0.01,
        "pooled PF >= 1.3": (pooled["profit_factor"] or 0) >= 1.3,
        "pooled mean r > 0 at 2x costs": r["cost_sensitivity"]["2.0x"]["mean_r"] > 0,
        ">= 60% of eligible assets with positive net r": c["assets_positive"] / c["assets_total"] >= 0.6,
        "top 5 trades < 50% of pooled net profit": (c["top5_share_of_net"] or 1) < 0.5,
        "no single asset > 40% of pooled net profit": (c["max_asset_share_of_net"] or 1) <= 0.4,
        "Freqtrade path (listed assets): portfolio net > 0 and PF >= 1.3": bool(ft) and ft["net_usdt"] > 0 and ft["profit_factor"] >= 1.3,
    }
    negative = pooled["mean_r"] <= 0 or (pooled["profit_factor"] or 0) < 1.0
    verdict = "NEGATIVE" if negative else "SUPPORTIVE" if all(crit.values()) else "INCONCLUSIVE"
    return {"verdict": verdict, "criteria": crit, "failed": [k for k, v in crit.items() if not v], "negative_triggered": negative}


def cmd_report() -> dict[str, Any]:
    r = json.loads((OUT / "research.json").read_text())
    ft = json.loads((OUT / "freqtrade_path.json").read_text()) if (OUT / "freqtrade_path.json").exists() else None
    el = json.loads((OUT / "eligibility.json").read_text())
    res = {"protocol": "config/cross_market_v6.json (cross-market-v6.0), pre-registered in commit a54bf77; eligibility fixed in a5baff8 before scoring",
           "strategy": PROTO["strategy"], "window": PROTO["window"], "eligibility": el, "research_path": r,
           "freqtrade_path": ft, "classification": classify(r, ft),
           "evidence_label": "historical cross-market research (supporting evidence only; same calendar period as development)"}
    (ROOT / "reports" / "CROSS_MARKET_RESULTS.json").write_text(json.dumps(res, indent=2, default=str) + "\n")
    return res


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "download":
        cmd_download()
    elif cmd == "eligibility":
        print(json.dumps(cmd_eligibility(), indent=1))
    elif cmd == "report":
        print(json.dumps(cmd_report()["classification"], indent=1))
    elif cmd == "research":
        r = cmd_research()
        print(json.dumps({k: r[k] for k in ("harness_check", "pooled", "test", "concentration", "effective_sample", "portfolio")}, indent=1, default=str))
    else:
        raise SystemExit(__doc__)
