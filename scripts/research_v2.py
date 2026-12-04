#!/usr/bin/env python3
"""TradeMind V2 research orchestrator (pre-registered protocol: config/research_v2.json).

  python scripts/research_v2.py run [--stages families,ml,signal,benchmarks,gates,stress] [--force]
  python scripts/research_v2.py holdout --confirm   # only if VALIDATION_GATE.json lists DEV_PASS candidates

Development data is TRUNCATED at the holdout start before any indicator is computed, so holdout candles
cannot influence development results. Every candidate result is checkpointed (resumable) and every
experiment, including failures, is appended to reports/research_v2/experiment_log.jsonl.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import traceback
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from trademind.research import engine as E  # noqa: E402
from trademind.research import ml_v2 as ML  # noqa: E402
from trademind.research.simulator import CostModel  # noqa: E402
from trademind.research.stats_v2 import deflated_sharpe, holm, sharpe  # noqa: E402
from trademind.research.strategies_v2 import FAMILIES, ema_baseline, grid  # noqa: E402

PROTO = json.loads((ROOT / "config" / "research_v2.json").read_text())
OUT = ROOT / "reports" / "research_v2"
CACHE = ROOT / "user_data" / "research_cache" / "v2"
DATA = ROOT / "user_data" / "data" / PROTO["exchange"]
PAIRS = PROTO["universe"]["pairs"]
DEV = PROTO["periods"]["development_oos"]
DEV_START, DEV_END = pd.Timestamp(DEV["start"]).strftime("%Y-%m-%d"), pd.Timestamp(DEV["end"]).strftime("%Y-%m-%d")
EMB = PROTO["periods"]["embargo_days"]
WIN = PROTO["periods"]["ml_training_window_days"]
TRAIN_START = "2018-01-01"
C = PROTO["costs"]
COST = CostModel(per_side=C["fee_per_side"] + C["half_spread"] + C["slippage_per_side"], stop_extra=C["stop_extra_slippage"])
BOOT = PROTO["statistics"]["bootstrap"]
RB = PROTO["statistics"]["random_benchmark"]
BLOCKS = E.blocks(DEV_START, DEV_END, DEV["block_months"])


def code_hash() -> str:
    h = hashlib.sha256()
    for f in sorted((ROOT / "backend" / "trademind" / "research").glob("*.py")):
        h.update(f.read_bytes())
    h.update((ROOT / "config" / "research_v2.json").read_bytes())
    return h.hexdigest()[:12]


CODE = code_hash()


def log_experiment(rec: dict[str, Any]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "experiment_log.jsonl").open("a") as fh:
        fh.write(json.dumps({"ts": E.now(), "code": CODE, **rec}, default=str) + "\n")


def done(cid: str) -> dict[str, Any] | None:
    p = CACHE / "results" / f"{safe(cid)}.json"
    if p.exists():
        r = json.loads(p.read_text())
        if r.get("code") == CODE:
            return r
    return None


def safe(s: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_.@+" else "_" for ch in s)


def store(cid: str, kind: str, tf: str, trades: pd.DataFrame, extra: dict[str, Any]) -> dict[str, Any]:
    (CACHE / "trades").mkdir(parents=True, exist_ok=True)
    if len(trades):
        trades.to_parquet(CACHE / "trades" / f"{safe(cid)}.parquet")
    res = {"id": cid, "kind": kind, "tf": tf, "code": CODE, "metrics": E.evaluate(trades, DEV_START, DEV_END, COST, BOOT),
           **extra}
    E.save_json(CACHE / "results" / f"{safe(cid)}.json", res)
    log_experiment({"id": cid, "kind": kind, "tf": tf, "status": "ok", "trades": int(len(trades)),
                    "expectancy_r": res["metrics"].get("expectancy_r"), "profit_factor": res["metrics"].get("profit_factor")})
    return res


_markets: dict[str, E.Market] = {}


def market(tf: str) -> E.Market:
    if tf not in _markets:
        t0 = time.time()
        _markets[tf] = E.build_market(tf, PAIRS, DATA, end=DEV_END)  # holdout candles never loaded here
        print(f"  market {tf} built in {time.time() - t0:.0f}s ({sum(len(f) for f in _markets[tf].frames.values())} rows)", flush=True)
    return _markets[tf]


def stage_families(force: bool) -> None:
    for tf in PROTO["data"]["strategy_timeframes"]:
        m = market(tf)
        adaptive_parts = []
        all_cfgs: dict[str, Any] = {}
        for fam in FAMILIES:
            cid, gid = f"{fam}@{tf}", f"{fam}@{tf}+gated"
            cfgs = {c.key: c for c in grid(fam)}
            all_cfgs.update(cfgs)
            cfg_trades = {}
            for key, cfg in cfgs.items():
                p = CACHE / "configs" / f"{safe(key)}@{tf}.parquet"
                t = E.config_trades(cfg, None, m, COST, key)
                p.parent.mkdir(parents=True, exist_ok=True)
                if len(t):
                    t.to_parquet(p)
                cfg_trades[key] = t
                full = t[(t["entry_time"] >= pd.Timestamp(DEV_START, tz="UTC"))] if len(t) else t
                E.save_json(CACHE / "config_stats" / f"{safe(key)}@{tf}.json", {
                    "config": key, "tf": tf, "code": CODE, "trades": int(len(full)),
                    "trade_sharpe": sharpe(full["r"].to_numpy()) if len(full) > 2 else None,
                    "expectancy_r": float(full["r"].mean()) if len(full) else None})
            if not force and done(cid) and done(gid):
                print(f"  skip {cid} (checkpoint)")
                adaptive_parts.append(pd.read_parquet(CACHE / "trades" / f"{safe(gid)}.parquet")
                                      if (CACHE / "trades" / f"{safe(gid)}.parquet").exists() else pd.DataFrame())
                continue
            t0 = time.time()
            wf, sel = E.walk_forward(cfg_trades, BLOCKS, EMB, TRAIN_START)
            rnd = E.random_benchmark(m, wf, cfgs, COST, RB["draws"], RB["seed"])
            res = store(cid, "rules_walk_forward", tf, wf, {"selection": sel, "random_means": rnd.tolist()})
            gated, glog = E.regime_gate(cfg_trades, wf, BLOCKS, EMB, TRAIN_START, PROTO["gates"]["min_regime_trades"])
            rnd_g = E.random_benchmark(m, gated, cfgs, COST, RB["draws"], RB["seed"] + 1) if len(gated) else np.array([])
            store(gid, "rules_regime_gated", tf, gated, {"selection": sel, "gating": glog, "random_means": rnd_g.tolist()})
            adaptive_parts.append(gated)
            print(f"  {cid}: {res['metrics'].get('trades')} OOS trades, expectancy_r="
                  f"{res['metrics'].get('expectancy_r')}  ({time.time() - t0:.0f}s)", flush=True)
        aid = f"ADAPTIVE@{tf}"
        if force or not done(aid):
            parts = [p for p in adaptive_parts if len(p)]
            union = E.dedupe_overlaps(pd.concat(parts, ignore_index=True)) if parts else pd.DataFrame()
            rnd_a = E.random_benchmark(m, union, all_cfgs, COST, RB["draws"], RB["seed"] + 2) if len(union) else np.array([])
            store(aid, "adaptive_regime_portfolio", tf, union, {"members": FAMILIES, "random_means": rnd_a.tolist()})


def stage_ml(force: bool) -> None:
    ml = PROTO["budget"]
    for tf in ml["ml_meta_F2"]["timeframes"]:
        m = market(tf)
        cands = ML.meta_candidates(m, COST)
        X = ML.meta_features(cands, m)
        uid = f"F2_unfiltered@{tf}"
        res_cache: dict[str, Any] = {}
        for kind in ml["ml_meta_F2"]["models"]:
            cid = f"F2_{kind}@{tf}"
            if not force and done(cid):
                continue
            t0 = time.time()
            try:
                r = ML.run_meta(cands, X, kind, BLOCKS, EMB, WIN)
            except Exception as exc:  # record failures too
                log_experiment({"id": cid, "status": "error", "error": repr(exc), "trace": traceback.format_exc()[-800:]})
                continue
            res_cache["unfiltered"] = r["unfiltered"]
            store(cid, "ml_meta_labelling", tf, r["accepted"], {"folds": r["folds"], "model": kind})
            print(f"  {cid}: accepted {len(r['accepted'])} of {len(r['unfiltered'])} ({time.time() - t0:.0f}s)", flush=True)
        if (force or not done(uid)) and "unfiltered" in res_cache:
            store(uid, "deterministic_union_no_ml", tf, res_cache["unfiltered"], {"members": FAMILIES})
        for h in ml["ml_direct_F1"]["horizons"]:
            for kind in ("logistic", "lightgbm_reg"):
                cid = f"F1_{kind}_h{h}@{tf}"
                if not force and done(cid):
                    continue
                t0 = time.time()
                try:
                    r = ML.run_direct(m, h, kind, BLOCKS, EMB, WIN, COST)
                except Exception as exc:
                    log_experiment({"id": cid, "status": "error", "error": repr(exc), "trace": traceback.format_exc()[-800:]})
                    continue
                store(cid, "ml_direct", tf, r["trades"], {"folds": r["folds"], "model": kind, "horizon": h})
                print(f"  {cid}: {len(r['trades'])} trades ({time.time() - t0:.0f}s)", flush=True)


def stage_signal(force: bool) -> None:
    S = PROTO["budget"]["signal_study_S"]
    out = OUT / "signal_study.json"
    results = json.loads(out.read_text()) if out.exists() and not force else {}
    results = {k: v for k, v in results.items() if v.get("code") == CODE}
    for tf in S["timeframes"]:
        m = market(tf)
        for h in S["horizons"]:
            for kind in S["models"]:
                key = f"{kind}|{tf}|h{h}"
                if key in results:
                    continue
                t0 = time.time()
                sub = S["5m_training_subsample_every"] if tf == "5m" else 1
                r = ML.signal_study(m, h, kind, BLOCKS, EMB, WIN, subsample=sub, hurdle=2 * COST.per_side)
                results[key] = {**r, "code": CODE}
                E.save_json(out, results)
                log_experiment({"id": f"S_{key}", "kind": "signal_study", "status": "ok", "mean_ic": r["mean_ic"],
                                "p": r["p_value"]})
                print(f"  S {key}: mean IC={r['mean_ic']}, t={r['ic_t']} ({time.time() - t0:.0f}s)", flush=True)
        _markets.pop(tf, None) if tf == "5m" else None


def stage_benchmarks(force: bool) -> None:
    bh = E.buy_and_hold(DATA, PAIRS, DEV_START, DEV_END)
    E.save_json(OUT / "benchmarks.json", {"buy_and_hold": bh, "cash": {"net_return": 0.0, "max_drawdown": 0.0},
                                           "period": [DEV_START, DEV_END], "code": CODE})
    cid = "EMA_BASELINE_v1rule@15m"
    if force or not done(cid):
        m = market("15m")
        t = E.config_trades(None, lambda fr: ema_baseline(fr, "15m"), m, COST, "EMA_v1",
                            start=pd.Timestamp(DEV_START, tz="UTC"))
        t = t[t["entry_time"] < pd.Timestamp(DEV_END, tz="UTC")]
        store(cid, "benchmark_fixed_rule", "15m", t, {})


def all_results() -> list[dict[str, Any]]:
    rs = []
    for p in sorted((CACHE / "results").glob("*.json")):
        r = json.loads(p.read_text())
        if r.get("code") == CODE:
            rs.append(r)
    return rs


def meta_random_means(r: dict[str, Any], draws: int = 200, seed: int = 5) -> list[float]:
    """Benchmark for meta-labelling: accept the same NUMBER of candidates per block at random."""
    acc_p = CACHE / "trades" / f"{safe(r['id'])}.parquet"
    unf_p = CACHE / "trades" / f"{safe('F2_unfiltered@' + r['tf'])}.parquet"
    if not acc_p.exists() or not unf_p.exists():
        return []
    acc, unf = pd.read_parquet(acc_p), pd.read_parquet(unf_p)
    rng = np.random.default_rng(seed)
    counts = acc.groupby("block").size()
    pools = {b: unf.loc[unf["block"] == b, "r"].to_numpy() for b in counts.index}
    out = []
    for _ in range(draws):
        parts = [rng.choice(pools[b], size=min(n, len(pools[b])), replace=False) for b, n in counts.items() if len(pools[b])]
        out.append(float(np.concatenate(parts).mean()) if parts else float("nan"))
    return out


def classify(r: dict[str, Any], adj_p: float | None, dsr: dict[str, Any], g: dict[str, Any], improves: bool | None) -> dict[str, Any]:
    m = r["metrics"]
    n = m.get("trades", 0)
    checks: dict[str, Any] = {}
    boot = m.get("bootstrap") or {}
    enough = n >= g["min_oos_trades"]
    checks["sample_size"] = enough
    checks["holm_significant_positive_expectancy"] = (adj_p is not None and adj_p < g["holm_alpha"] and (m.get("expectancy_r") or 0) > 0)
    checks["profit_factor"] = (m.get("profit_factor") or 0) >= g["min_profit_factor"]
    checks["max_drawdown"] = (m.get("max_drawdown") if n else 1.0) <= g["max_drawdown"]
    checks["cost_stress_2x"] = (m.get("stress_2x_expectancy_r") or -1) > 0
    rnd = np.array(r.get("random_means") or [], dtype=float)
    from trademind.research.stats_v2 import random_benchmark_p
    rp = random_benchmark_p(m.get("expectancy_r") or -1, rnd) if len(rnd) else None
    checks["beats_random_entries"] = None if rp is None else bool(rp < g["random_benchmark_p"])
    blocks = [b for b in (m.get("by_block") or {}).values() if b["trades"] > 0]
    share = np.mean([b["net"] > 0 for b in blocks]) if blocks else 0.0
    checks["block_stability"] = share >= g["min_positive_block_share"]
    regs = {k: v for k, v in (m.get("by_gate_regime") or {}).items() if v["trades"] >= g["min_regime_trades"]}
    checks["regime_stability"] = bool(regs) and all(v["expectancy_ret_net"] >= g["min_regime_expectancy"] for v in regs.values())
    pairs = {k: v for k, v in (m.get("by_pair") or {}).items() if v["trades"] >= g["min_pair_trades"]}
    checks["both_pairs_positive"] = len(pairs) == len(PAIRS) and all(v["expectancy_r"] > 0 for v in pairs.values())
    checks["deflated_sharpe"] = (dsr.get("dsr_prob") or 0) >= g["min_deflated_sharpe_prob"]
    if improves is not None:
        checks["ml_improves_on_same_candidates"] = improves
    clear_loss = boot.get("ci_hi") is not None and boot["ci_hi"] < 0
    if all(v is True for v in checks.values()):
        status = "DEV_PASS"
    elif not enough:
        status = "FAIL" if clear_loss else "INCONCLUSIVE"
    elif any(v is False for v in checks.values()):
        status = "FAIL"
    else:
        status = "INCONCLUSIVE"  # only un-evaluable checks remain
    return {"status": status, "checks": checks, "holm_p": adj_p, "random_p": rp, "positive_block_share": float(share),
            "dsr": dsr}


def stage_gates(force: bool) -> None:
    g = PROTO["gates"]
    rs = [r for r in all_results() if r["kind"] != "benchmark_fixed_rule"]
    raw_p = {r["id"]: (r["metrics"].get("bootstrap") or {}).get("p_value") for r in rs}
    adj = holm(raw_p)
    # Dispersion of Sharpe estimates across trials, using only trials with >= 30 trades: Sharpe ratios of
    # 1-5-trade configurations are noise and would inflate SR0 (correction #7 in reports/PROTOCOL_CHANGES.md).
    cfg_stats = [json.loads(p.read_text()) for p in (CACHE / "config_stats").glob("*.json")]
    trial_sr = [c["trade_sharpe"] for c in cfg_stats if c.get("trade_sharpe") is not None and (c.get("trades") or 0) >= 30]
    trial_sr += [r["metrics"]["trade_sharpe"] for r in rs
                 if r["metrics"].get("trade_sharpe") is not None and (r["metrics"].get("trades") or 0) >= 30]
    n_trials = len(list((CACHE / "config_stats").glob("*.json"))) + len(rs)
    by_id = {r["id"]: r for r in rs}
    out = {"generated_at": E.now(), "code": CODE, "protocol": "config/research_v2.json", "n_candidates_tested": len(rs),
           "n_trials_for_dsr": n_trials, "period": [DEV_START, DEV_END], "candidates": {}}
    for r in rs:
        trades_p = CACHE / "trades" / f"{safe(r['id'])}.parquet"
        x = pd.read_parquet(trades_p)["r"].to_numpy() if trades_p.exists() else np.array([])
        dsr = deflated_sharpe(x, trial_sr, n_trials) if len(x) > 2 else {"dsr_prob": None}
        if r["kind"] == "ml_meta_labelling" and not r.get("random_means"):
            r["random_means"] = meta_random_means(r)
        improves = None
        if r["kind"] == "ml_meta_labelling":
            base = by_id.get(f"F2_unfiltered@{r['tf']}")
            improves = bool(base and (r["metrics"].get("expectancy_r") or -1) > (base["metrics"].get("expectancy_r") or 0)
                            and (r["metrics"].get("trades") or 0) >= g["min_oos_trades"])
        out["candidates"][r["id"]] = {**classify(r, adj.get(r["id"]), dsr, g, improves), "kind": r["kind"], "tf": r["tf"],
                                      "trades": r["metrics"].get("trades"), "expectancy_r": r["metrics"].get("expectancy_r")}
    passing = sorted((k for k, v in out["candidates"].items() if v["status"] == "DEV_PASS"),
                     key=lambda k: out["candidates"][k]["holm_p"] or 1)[: g["max_frozen_candidates"]]
    out["dev_pass"] = passing
    out["overall"] = "DEV_PASS_CANDIDATES_FROZEN" if passing else "NO_CANDIDATE_PASSED_DEVELOPMENT"
    out["holdout"] = "may be opened once (make research-holdout)" if passing else "SEALED (no candidate qualified)"
    E.save_json(OUT / "gates.json", out)
    print(f"  gates: {len(rs)} candidates, DEV_PASS={passing}", flush=True)


def stage_stress(force: bool) -> None:
    gates = json.loads((OUT / "gates.json").read_text())
    ranked = sorted(gates["candidates"].items(), key=lambda kv: (kv[1]["holm_p"] if kv[1]["holm_p"] is not None else 2))
    top = [k for k, v in ranked if (v.get("trades") or 0) >= 30][:3]
    out = {"generated_at": E.now(), "code": CODE, "note": "Top-3 candidates by Holm-adjusted p (not necessarily passing).",
           "candidates": {}}
    for cid in top:
        t = pd.read_parquet(CACHE / "trades" / f"{safe(cid)}.parquet")
        res: dict[str, Any] = {}
        for bal in PROTO["account_size_scenarios_usdt"]:
            res[f"account_{bal}"] = E.portfolio_sim(t, bal, COST, dd_halt=0.10)
            res[f"account_{bal}_no_dd_halt"] = E.portfolio_sim(t, bal, COST, dd_halt=None)
        from trademind.research.simulator import reprice, sized_return
        for name, cm in (("latency_note", None), ("costs_x2", COST.scaled(2.0)), ("slippage_plus_0.1pct", CostModel(COST.per_side + 0.001, COST.stop_extra)),
                         ("stop_slippage_0.3pct", CostModel(COST.per_side, 0.003))):
            if cm is None:
                continue
            r2 = sized_return(reprice(t, cm), t["stop_frac"], cm.per_side)
            res[name] = {"expectancy_r": float(np.mean(r2)), "net_compounded": float(np.prod(1 + r2) - 1)}
        rng = np.random.default_rng(9)
        keep = rng.random(len(t)) >= 0.10
        res["missed_fills_10pct"] = {"expectancy_r": float(t.loc[keep, "r"].mean()), "trades": int(keep.sum())}
        part = np.where(rng.random(len(t)) < 0.25, 0.5, 1.0)
        res["partial_fills_50pct_on_25pct"] = {"expectancy_r": float(np.mean(t["r"].to_numpy() * part))}
        crash = {}
        for name, (a, b) in PROTO["crash_windows"].items():
            w = t[(t["entry_time"] >= pd.Timestamp(a, tz="UTC")) & (t["entry_time"] < pd.Timestamp(b, tz="UTC"))]
            crash[name] = {"trades": int(len(w)), "net": float(np.prod(1 + w["r"]) - 1) if len(w) else 0.0,
                           "oos": pd.Timestamp(a) >= pd.Timestamp(DEV_START)}
        res["crash_windows"] = crash
        out["candidates"][cid] = res
    # latency stress needs re-simulation: rerun the walk-forward of the top rules candidate with +1 bar latency
    E.save_json(OUT / "stress.json", out)
    print(f"  stress: {list(out['candidates'])}", flush=True)


def stage_features(force: bool) -> None:
    """DIAGNOSTIC (not a strategy candidate): feature importance, stability, correlation and group ablation for the
    LightGBM meta-labelling model on 15m (the timeframe with the most candidate trades)."""
    from trademind.research.features_v2 import FEATURE_GROUPS

    out_p = OUT / "feature_analysis.json"
    if out_p.exists() and not force and json.loads(out_p.read_text()).get("code") == CODE:
        return
    m = market("15m")
    cands = ML.meta_candidates(m, COST)
    X = ML.meta_features(cands, m)
    full = ML.run_meta(cands, X, "lightgbm", BLOCKS, EMB, WIN)
    folds = [f for f in full["folds"] if f.get("status") == "ok"]
    imp = pd.DataFrame([f["importances"] for f in folds]).fillna(0.0)
    mean_imp = imp.mean().sort_values(ascending=False)
    ranks = imp.rank(axis=1)
    stab = ranks.T.corr(method="spearman").to_numpy()
    stability = float(np.nanmean(stab[np.triu_indices_from(stab, k=1)])) if len(folds) > 1 else None
    sample = X.iloc[: max(1, int(len(X) * 0.3))]  # earliest 30% only (training-era data) for correlation analysis
    corr = sample[[c for c in X.columns if c.startswith("f_")]].rank().corr().abs()
    pairs = [(a, b, float(corr.loc[a, b])) for i, a in enumerate(corr.columns) for b in corr.columns[i + 1:]
             if corr.loc[a, b] > 0.9]

    def summary(res: dict[str, Any]) -> dict[str, Any]:
        ok = [f for f in res["folds"] if f.get("status") == "ok"]
        acc = res["accepted"]
        return {"mean_auc": float(np.nanmean([f["auc"] for f in ok if f.get("auc") is not None])) if ok else None,
                "mean_brier_skill": float(np.mean([1 - f["brier"] / f["brier_climatology"] for f in ok])) if ok else None,
                "accepted": int(len(acc)), "accepted_expectancy_r": float(acc["r"].mean()) if len(acc) else None}

    ablation = {"full": summary(full)}
    for grp, feats in FEATURE_GROUPS.items():
        cols = [c for c in X.columns if c not in {f"f_{f}" for f in feats}]
        ablation[f"without_{grp}"] = summary(ML.run_meta(cands, X[cols], "lightgbm", BLOCKS, EMB, WIN))
    unf = full["unfiltered"]
    E.save_json(out_p, {"code": CODE, "model": "lightgbm meta-labelling @15m", "folds": len(folds),
                        "mean_importance": mean_imp.head(40).to_dict(), "importance_rank_stability_spearman": stability,
                        "high_correlation_pairs_gt_0.9": pairs, "ablation": ablation,
                        "unfiltered_expectancy_r": float(unf["r"].mean()) if len(unf) else None,
                        "note": "Diagnostic only; no configuration derived from this analysis is a strategy candidate."})
    log_experiment({"id": "FEATURES_diagnostic@15m", "kind": "feature_analysis", "status": "ok"})
    print(f"  feature analysis: stability={stability}, {len(pairs)} highly correlated pairs", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--stages", default="families,benchmarks,ml,signal,gates,stress")
    r.add_argument("--force", action="store_true")
    h = sub.add_parser("holdout")
    h.add_argument("--confirm", action="store_true")
    a = ap.parse_args()
    if a.cmd == "holdout":
        gates = json.loads((OUT / "gates.json").read_text())
        if not gates.get("dev_pass"):
            print("Refusing: no candidate passed the development gates; the holdout stays sealed.")
            return 2
        if not a.confirm:
            print("Refusing: pass --confirm once the frozen candidates are committed.")
            return 2
        print("Holdout evaluation is implemented only for frozen DEV_PASS candidates; see docs/RESEARCH_PROTOCOL.md")
        return 2
    print(f"V2 research code={CODE} dev={DEV_START}->{DEV_END} blocks={len(BLOCKS)}", flush=True)
    for stage in a.stages.split(","):
        t0 = time.time()
        print(f"[{E.now()[11:19]}] stage {stage}", flush=True)
        {"families": stage_families, "ml": stage_ml, "signal": stage_signal, "benchmarks": stage_benchmarks,
         "gates": stage_gates, "stress": stage_stress, "features": stage_features}[stage](a.force)
        print(f"[{E.now()[11:19]}] stage {stage} done in {time.time() - t0:.0f}s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
