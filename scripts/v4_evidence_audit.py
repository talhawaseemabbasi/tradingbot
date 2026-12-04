#!/usr/bin/env python3
"""V4 section 6 - audit of the statistical and execution evidence (read-only, deterministic, no network, no Docker).

Outputs: reports/research_v4/evidence_audit.json and reports/V4_EVIDENCE_AUDIT.md

Uses ONLY existing outputs: reports/research_v2/*.json, reports/research_v3/{results,research_side,parity,diagnostics}.json,
user_data/research_cache/v2 and v3 (cached development-period trades/results) and the Freqtrade exports in
reports/runs/v3_ft/*/results. No research, grid search, optimisation or tuning is run; no candle is loaded. Every
recomputed statistic is first checked against the stored value it reproduces (section "reproduction").
Descriptive numbers here are development-period history, not expected returns.

Run: PYTHONPATH=backend .venv/bin/python scripts/v4_evidence_audit.py
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats as sps

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

import report  # noqa: E402  (load_export only)

from trademind.research.simulator import sized_return  # noqa: E402
from trademind.research.stats_v2 import bootstrap_mean, holm  # noqa: E402
from trademind.research_v3.engine_v3 import deflated_sharpe_v3  # noqa: E402

OUT_JSON = ROOT / "reports" / "research_v4" / "evidence_audit.json"
OUT_MD = ROOT / "reports" / "V4_EVIDENCE_AUDIT.md"
V2C = ROOT / "user_data" / "research_cache" / "v2"
V3C = ROOT / "user_data" / "research_cache" / "v3"
FT_DIR = ROOT / "reports" / "runs" / "v3_ft"
R3 = json.loads((ROOT / "reports" / "research_v3" / "results.json").read_text())
RS = json.loads((ROOT / "reports" / "research_v3" / "research_side.json").read_text())
G2 = json.loads((ROOT / "reports" / "research_v2" / "gates.json").read_text())
P2 = json.loads((ROOT / "config" / "research_v2.json").read_text())
P3 = json.loads((ROOT / "config" / "research_v3.json").read_text())
CIDS = list(R3["candidates"])
TF_MIN = {"1h": 60, "4h": 240}
PER_SIDE = P2["costs"]["fee_per_side"] + P2["costs"]["half_spread"] + P2["costs"]["slippage_per_side"]
BOOT3 = P3["multiple_testing"]["v3_bootstrap"]
MIN_TRIAL_TRADES = 30  # PROTOCOL_CHANGES #7 / #8 (same constant as scripts/research_v3.py)
EXPERIMENT_SOURCES = {"EXP_BO1H_v1": "C_breakout@1h", "EXP_BO4H_v1": "C_breakout@4h", "EXP_MOM4H_v1": "D_momentum@4h",
                      "EXP_ADAPT4H_v1": "ADAPTIVE@4h", "EXP_BO4H_V3_v1": "BO_V3@4h"}
MATERIAL = {"ratio_dev": 0.10, "min_matched_share": 0.95}


def safe(s: str) -> str:  # identical to scripts/research_v2.safe
    return "".join(ch if ch.isalnum() or ch in "-_.@+" else "_" for ch in s)


def f(x: Any, nd: int = 3) -> str:
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return "n/a"
    if isinstance(x, float):
        return f"{x:.{nd}g}" if abs(x) < 10 ** -nd else f"{x:.{nd}f}"
    return str(x)


def pct(x: Any, nd: int = 1) -> str:
    return "n/a" if x is None else f"{100 * x:.{nd}f}%"


# ----------------------------------------------------------------------------------------------- data access
def research_trades(cid: str) -> pd.DataFrame:
    return pd.read_parquet(V3C / "trades" / f"{safe(cid)}.parquet")


def ft_frame(cid: str) -> pd.DataFrame:
    """Freqtrade trades in the research schema (same mapping as scripts/research_v3.ft_to_research_frame, without
    the regime columns, which need market data)."""
    t = report.load_export(FT_DIR / safe(cid) / "results")["trades"]
    reg = json.loads((FT_DIR / safe(cid) / "registry.json").read_text())["strategies"]
    tf_of = {e["id"]: e["tf"] for e in reg}
    fam_of = {e["id"]: f"{e['family']}@{e['tf']}" for e in reg}
    out = pd.DataFrame({"pair": t["pair"], "entry_time": t["open_date"], "exit_time": t["close_date"],
                        "ret_net": t["profit_ratio"], "profit_abs": t["profit_abs"], "exit_reason": t["exit_reason"],
                        "stop_frac": 1 - t["stop_loss_abs"] / t["open_rate"], "tag": t["enter_tag"].str[3:]})
    out["tf"] = out["tag"].map(tf_of)
    out["member_key"] = out["tag"].map(fam_of)
    out["r"] = sized_return(out["ret_net"], out["stop_frac"], PER_SIDE)
    return out.sort_values("exit_time").reset_index(drop=True)


def member_key(name: str) -> str:
    """Research member name -> '<family>@<tf>' as in the Freqtrade registry (BO_V3 is the C3_breakout family)."""
    fam, tf = name.split("@")
    return f"{'C3_breakout' if fam == 'BO_V3' else fam}@{tf}"


def member_trades(cid: str) -> dict[str, pd.DataFrame]:
    """Standalone research trade lists a portfolio was combined from (V3 members from the V3 cache, V2 members from
    the V2 cache); a single strategy is its own member."""
    out = {}
    for m in RS[cid].get("members") or [cid]:
        p = V3C / "trades" / f"{safe(m)}.parquet"
        out[m] = pd.read_parquet(p if p.exists() else V2C / "trades" / f"{safe(m)}.parquet")
    return out


def risk_cfg(cid: str) -> dict[str, Any]:
    return json.loads((FT_DIR / safe(cid) / "risk.json").read_text())


def v2_pvalues() -> dict[str, float | None]:
    out = {}
    for cid in G2["candidates"]:
        r = json.loads((V2C / "results" / f"{safe(cid)}.json").read_text())
        out[cid] = (r["metrics"].get("bootstrap") or {}).get("p_value")
    return out


def trial_sharpes() -> tuple[list[float], list[int], dict[str, int]]:
    """Rebuilds the DSR trial dispersion exactly as scripts/research_v3.v2_trials + cmd_gates (cached outputs only)."""
    srs, ns, cnt = [], [], {"v2_config_stats_files": 0, "v2_candidates": 0, "v3_grid_configs": 0}
    for p in sorted((V2C / "config_stats").glob("*.json")):
        c = json.loads(p.read_text())
        cnt["v2_config_stats_files"] += 1
        if c.get("trade_sharpe") is not None and (c.get("trades") or 0) >= MIN_TRIAL_TRADES:
            srs.append(c["trade_sharpe"])
            ns.append(int(c.get("trades") or 0))
    for cid in G2["candidates"]:
        m = json.loads((V2C / "results" / f"{safe(cid)}.json").read_text())["metrics"]
        cnt["v2_candidates"] += 1
        if m.get("trade_sharpe") is not None and (m.get("trades") or 0) >= MIN_TRIAL_TRADES:
            srs.append(m["trade_sharpe"])
            ns.append(int(m.get("trades") or 0))
    for r in RS.values():
        for c in r.get("config_stats", []):
            cnt["v3_grid_configs"] += 1
            if c.get("trade_sharpe") is not None and (c.get("trades") or 0) >= MIN_TRIAL_TRADES:
                srs.append(c["trade_sharpe"])
                ns.append(c["trades"])
    cnt["in_dispersion_ge_30_trades"] = len(srs)
    return srs, ns, cnt


# ----------------------------------------------------------------------------------------------- (a) multiple testing
def clopper_pearson(k: int, n: int, a: float = 0.05) -> tuple[float, float]:
    lo = 0.0 if k == 0 else float(sps.beta.ppf(a / 2, k, n - k + 1))
    hi = 1.0 if k == n else float(sps.beta.ppf(1 - a / 2, k + 1, n - k))
    return lo, hi


def multiple_testing() -> dict[str, Any]:
    v2p = v2_pvalues()
    v3p = {c: R3["candidates"][c]["raw_p_used"] for c in CIDS}
    base = {**v2p, **v3p}
    adj = holm(base)
    repro = {c: {"stored": R3["candidates"][c]["holm_p"], "recomputed": adj[c],
                 "match": abs((adj[c] or 0) - R3["candidates"][c]["holm_p"]) < 1e-12} for c in CIDS}
    adj2 = holm(v2p)
    v2_repro = all(abs((adj2[c] or -1) - (G2["candidates"][c].get("holm_p") or -1)) < 1e-12 for c in v2p)
    untested = sorted(c for c, p in base.items() if p is None)
    m_eff = sum(p is not None for p in base.values())

    v1 = json.loads((ROOT / "reports" / "research_metrics.json").read_text())["periods"]["development"]
    v1_ci = {k: v1[k]["bootstrap"]["expectancy_ratio_ci95"] for k in ("lgbm", "rf", "ema")}
    ema_b = json.loads((V2C / "results" / "EMA_BASELINE_v1rule@15m.json").read_text())
    sig = json.loads((ROOT / "reports" / "research_v2" / "signal_study.json").read_text())
    sig_p = {f"signal_study:{k}": v.get("p_value") for k, v in sig.items() if v.get("p_value") is not None}

    def scen(name: str, desc: str, p: dict[str, float | None]) -> dict[str, Any]:
        a = holm(p)
        return {"scenario": name, "description": desc, "m_effective": sum(v is not None for v in p.values()),
                "holm_p": {c: a[c] for c in CIDS}, "BO_V3@4h_below_0.05": bool(a["BO_V3@4h"] is not None and a["BO_V3@4h"] < 0.05)}

    ones = {c: (1.0 if p is None else p) for c, p in base.items()}
    v1_add = {"V1:lgbm": 1.0, "V1:rf": 1.0}
    scenarios = [
        scen("S0_registered", f"as registered: V2 recorded p-values + V3 raw_p_used; {len(untested)} untested (p=None) excluded by holm()", base),
        scen("S1_untested_as_p1", "the 16 V2 candidates without a p-value counted as tested with p=1 (m=77, the reported family size)", ones),
        scen("S2_plus_V1_ml", "S0 + V1 FreqAI lgbm and rf (p=1: their expectancy CIs lie wholly below 0)", {**base, **v1_add}),
        scen("S3_untested_p1_plus_V1_ml", "S1 + V1 lgbm and rf (m=79)", {**ones, **v1_add}),
        scen("S4_plus_V1_ema_and_v2_baseline", "S3 + V1 EMA rule (p=1) + V2 EMA_BASELINE_v1rule@15m (stored p "
             f"{(ema_b['metrics'].get('bootstrap') or {}).get('p_value')}) (m=81)",
             {**ones, **v1_add, "V1:ema": 1.0, "EMA_BASELINE_v1rule@15m": (ema_b["metrics"].get("bootstrap") or {}).get("p_value")}),
        scen("S5_plus_signal_study", f"S4 + the {len(sig_p)} V2 ML signal-study IC tests with their stored p-values (m={81 + len(sig_p)})",
             {**ones, **v1_add, "V1:ema": 1.0, "EMA_BASELINE_v1rule@15m": (ema_b["metrics"].get("bootstrap") or {}).get("p_value"), **sig_p}),
    ]
    p4 = R3["candidates"]["BO_V3@4h"]["raw_p_used"]
    n_trials = int(str(P3["trial_count_for_dsr"]).rsplit("=", 1)[-1])
    scenarios.append({"scenario": "S6_bonferroni_all_trials", "description": f"upper bound: every one of the {n_trials} DSR trials "
                      "treated as a separate hypothesis (Bonferroni)", "m_effective": n_trials,
                      "holm_p": {"BO_V3@4h": min(1.0, n_trials * p4)}, "BO_V3@4h_below_0.05": n_trials * p4 < 0.05})
    nb = int(BOOT3["n"])
    k = round(p4 * (nb + 1)) - 1
    lo, hi = clopper_pearson(k, nb)
    mc = {"raw_p": p4, "n_boot": nb, "p_floor": 1 / (nb + 1), "null_exceedances": k,
          "p_95ci_monte_carlo": [(1 + lo * nb) / (nb + 1), (1 + hi * nb) / (nb + 1)],
          "holm_p_95ci_at_m_effective": [min(1, m_eff * (1 + lo * nb) / (nb + 1)), min(1, m_eff * (1 + hi * nb) / (nb + 1))],
          "holm_p_95ci_at_m77": [min(1, 77 * (1 + lo * nb) / (nb + 1)), min(1, 77 * (1 + hi * nb) / (nb + 1))],
          "note": "Monte Carlo resolution of the registered bootstrap p only (exceedance count ~ Binomial); the registered value stands."}
    v2_floor = 1 / (int(P2["statistics"]["bootstrap"]["n"]) + 1)
    return {"reported_family_size": R3["holm_family_size"], "m_effective_in_holm": m_eff, "untested_without_p": untested,
            "reproduction": {"v3_holm_from_cached_p": repro, "v2_gates_holm_reproduced": v2_repro},
            "bootstrap_resolution": {"v2_n_boot": int(P2["statistics"]["bootstrap"]["n"]), "v2_p_floor": v2_floor, "v3_p_floor": 1 / (nb + 1)},
            "v1_expectancy_ci95": v1_ci, "scenarios": scenarios, "bo_v3_4h_monte_carlo": mc}


def dsr_audit() -> dict[str, Any]:
    srs, ns, cnt = trial_sharpes()
    n_trials = int(str(P3["trial_count_for_dsr"]).rsplit("=", 1)[-1])
    out: dict[str, Any] = {"registered": P3["trial_count_for_dsr"], "counts": cnt,
                           "count_check": cnt["v2_config_stats_files"] + cnt["v2_candidates"] == 263 and cnt["v3_grid_configs"] == 32,
                           "candidates": {}}
    for cid in CIDS:
        x = research_trades(cid)["r"].to_numpy()
        d = deflated_sharpe_v3(x, srs, ns, n_trials)
        st = R3["candidates"][cid]["research"]["dsr"]
        out["candidates"][cid] = {"sr": d["sr"], "sr0": d["sr0"], "dsr_prob": d["dsr_prob"],
                                  "reproduces_stored": abs(d["sr0"] - st["sr0"]) < 1e-9 and abs(d["dsr_prob"] - st["dsr_prob"]) < 1e-12}
    x = research_trades("BO_V3@4h")["r"].to_numpy()
    ema = json.loads((V2C / "results" / "EMA_BASELINE_v1rule@15m.json").read_text())["metrics"]
    sens = {}
    for label, extra_n, extra_sr in (("N=301 (registered)", 0, []), ("+EMA baseline (N=302, Sharpe added)", 1, [(ema["trade_sharpe"], ema["trades"])]),
                                     ("+V1 lgbm/rf/ema (N=304)", 3, []), ("+signal study 32 (N=333)", 32, []), ("N=1000", 699, [])):
        s2 = srs + [a for a, _ in extra_sr]
        n2 = ns + [b for _, b in extra_sr]
        d = deflated_sharpe_v3(x, s2, n2, n_trials + extra_n)
        sens[label] = {"sr0": d["sr0"], "dsr_prob": d["dsr_prob"]}
    pass_n = [n for n in range(2, n_trials + 1) if (deflated_sharpe_v3(x, srs, ns, n)["dsr_prob"] or 0) >= 0.95]
    even_n = [n for n in range(2, n_trials + 1) if deflated_sharpe_v3(x, srs, ns, n)["sr0"] <= deflated_sharpe_v3(x, srs, ns, n)["sr"]]
    out["bo_v3_4h_sensitivity"] = sens
    out["bo_v3_4h_max_trials_for_dsr_pass"] = max(pass_n) if pass_n else None
    out["bo_v3_4h_max_trials_for_sr_above_sr0"] = max(even_n) if even_n else None
    return out


def attempts_inventory(mt: dict[str, Any], dsr: dict[str, Any]) -> list[dict[str, Any]]:
    sig_n = len(json.loads((ROOT / "reports" / "research_v2" / "signal_study.json").read_text()))
    abl = len(json.loads((ROOT / "reports" / "research_v2" / "feature_analysis.json").read_text())["ablation"])
    diag = json.loads((ROOT / "reports" / "research_v3" / "diagnostics.json").read_text())
    cs = {p.stem for p in (V2C / "config_stats").glob("*.json")}
    ps = [x["config"] for v in diag.values() for x in v["parameter_sensitivity"]]
    par = json.loads((ROOT / "reports" / "research_v3" / "parity.json").read_text())
    return [
        {"attempt": "V2 strategy candidates", "n": len(G2["candidates"]), "holm": f"yes ({len(G2['candidates']) - len(mt['untested_without_p'])} with p; "
         f"{len(mt['untested_without_p'])} without p are dropped by holm())", "dsr_n": "yes", "verdict": "correct (see m discrepancy)"},
        {"attempt": "V2 grid configurations (walk-forward inputs)", "n": dsr["counts"]["v2_config_stats_files"], "holm": "no", "dsr_n": "yes",
         "verdict": "correct: configs are components of candidate procedures, not separate hypotheses; selection is penalised by DSR"},
        {"attempt": "V3 grid configurations", "n": dsr["counts"]["v3_grid_configs"], "holm": "no", "dsr_n": "yes", "verdict": "correct"},
        {"attempt": "V3 candidates (research + Freqtrade path)", "n": len(CIDS), "holm": "yes (raw p = max of both engines)", "dsr_n": "yes",
         "verdict": "correct; the Freqtrade path is the same hypothesis, combined conservatively"},
        {"attempt": "V3 diagnostics parameter_sensitivity", "n": len(ps), "holm": "no", "dsr_n": f"already ({sum(p in cs for p in ps)}/{len(ps)} are V2 config_stats)",
         "verdict": "correct: re-reads of existing V2 trials, nothing new evaluated"},
        {"attempt": "V2 EMA_BASELINE_v1rule@15m (benchmark)", "n": 1, "holm": "no", "dsr_n": "no",
         "verdict": "benchmark, not a candidate; adding it changes nothing material (sensitivity S4 / DSR +1)"},
        {"attempt": "V2 ML signal study (IC tests)", "n": sig_n, "holm": "no", "dsr_n": "no",
         "verdict": "predictability study, not a trading procedure; arguably part of the research history -> sensitivity S5"},
        {"attempt": "V2 feature ablation (meta-labelling diagnostics)", "n": abl, "holm": "no", "dsr_n": "no",
         "verdict": "diagnostic only (feature_analysis.json note); no configuration became a candidate"},
        {"attempt": "V1 FreqAI lgbm / rf, V1 EMA rule (+ random, buy-and-hold baselines, stress/diag variants)", "n": 3, "holm": "no", "dsr_n": "no",
         "verdict": "separate V1 protocol on overlapping development data (2022-01..2025-06); all clearly negative. "
                    "Under the 'never reset the multiple-testing history' rule they belong in the cumulative family -> sensitivities S2-S5 (no status changes)"},
        {"attempt": "Superseded recomputations (gates_before_fix7, results_before_fix8)", "n": 2, "holm": "n/a", "dsr_n": "n/a",
         "verdict": "same hypotheses recomputed after logged defect fixes; not new tests"},
        {"attempt": "Execution parity runs (ft_prefix / ft_A / ft_B) and V3 Freqtrade evaluations", "n": len(par), "holm": "no", "dsr_n": "no",
         "verdict": "implementation checks of fixed candidates; no selection"},
        {"attempt": "Smoke / lookahead / recursive / truncation backtests (2024 windows), experiment smoke, V4 equivalence runs", "n": None,
         "holm": "no", "dsr_n": "no", "verdict": "engineering checks of fixed code; no selection"},
    ]


# ----------------------------------------------------------------------------------------------- (b)(c)(d) parity
def match_one_to_one(rs: pd.DataFrame, ft: pd.DataFrame) -> list[tuple[int, int]]:
    pairs, used = [], set()
    for i in rs.sort_values("entry_time").index:
        x = rs.loc[i]
        tol = pd.Timedelta(minutes=TF_MIN.get(x["tf"], 240))
        g = ft[(ft["pair"] == x["pair"]) & ~ft.index.isin(list(used))]
        if not len(g):
            continue
        dt = (g["entry_time"] - x["entry_time"]).abs()
        if dt.min() <= tol:
            j = int(dt.idxmin())
            used.add(j)
            pairs.append((int(i), j))
    return pairs


def any_match_count(rs: pd.DataFrame, ft: pd.DataFrame) -> int:
    """The registered rule (scripts/research_v3.parity): any Freqtrade entry on the pair within one bar."""
    n = 0
    for pair, et, tf in zip(rs["pair"], rs["entry_time"], rs["tf"], strict=True):
        g = ft[ft["pair"] == pair]
        if len(g) and ((g["entry_time"] - et).abs() <= pd.Timedelta(minutes=TF_MIN.get(tf, 240))).any():
            n += 1
    return n


def cooldowns(ft: pd.DataFrame, limit: int, minutes: int) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """Approximate reconstruction of the risk engine's consecutive-loss cooldown from the exported trades."""
    out, streak = [], 0
    for _, t in ft.sort_values("exit_time").iterrows():
        if t["profit_abs"] < 0:
            streak += 1
            if streak >= limit:
                out.append((t["exit_time"], t["exit_time"] + pd.Timedelta(minutes=minutes)))
                streak = 0
        else:
            streak = 0
    return out


def open_state(df: pd.DataFrame, t: pd.Timestamp, pair: str) -> tuple[bool, int]:
    o = df[(df["entry_time"] < t) & (df["exit_time"] > t)]
    return bool((o["pair"] == pair).any()), int(len(o))


def parity_one(cid: str) -> dict[str, Any]:
    rs = research_trades(cid).reset_index(drop=True)
    ft = ft_frame(cid)
    rep = R3["candidates"][cid]["parity"]
    rk = risk_cfg(cid)
    pairs = match_one_to_one(rs, ft)
    mi, mj = [i for i, _ in pairs], [j for _, j in pairs]
    ro, fo = rs.drop(index=mi), ft.drop(index=mj)
    r_all, f_all = float(rs["ret_net"].mean()), float(ft["ret_net"].mean())
    r_m, f_m = float(rs.loc[mi, "ret_net"].mean()), float(ft.loc[mj, "ret_net"].mean())
    paired = ft.loc[mj, "ret_net"].to_numpy() - rs.loc[mi, "ret_net"].to_numpy()
    rkey = (rs["member"].map(member_key) if "member" in rs else pd.Series(member_key(cid), index=rs.index)).loc[mi].to_numpy()
    same_member = rkey == ft.loc[mj, "member_key"].to_numpy()
    n_m = max(len(pairs), 1)
    members_all = member_trades(cid)
    keys = {(p, t) for m in members_all.values() for p, t in zip(m["pair"], m["entry_time"], strict=True)}
    subset = float(np.mean([(p, t) in keys for p, t in zip(rs["pair"], rs["entry_time"], strict=True)]))
    by_tf = {}
    for tf in sorted(set(rs["tf"]) | set(ft["tf"].dropna())):
        a, b = rs[rs["tf"] == tf], ft[ft["tf"] == tf]
        by_tf[tf] = {"research_n": int(len(a)), "research_mean": float(a["ret_net"].mean()) if len(a) else None,
                     "ft_n": int(len(b)), "ft_mean": float(b["ret_net"].mean()) if len(b) else None,
                     "research_only_n": int((ro["tf"] == tf).sum()), "ft_only_n": int((fo["tf"] == tf).sum())}
    w = rs["tf"].value_counts(normalize=True)
    mix_adj = sum(w[tf] * (by_tf[tf]["ft_mean"] or 0.0) for tf in w.index)
    cds = cooldowns(ft, int(rk.get("consecutive_loss_limit", 3)), int(rk.get("cooldown_minutes", 1440)))
    mx = int(rk.get("max_open_trades", 2))

    def why_research_only(x: pd.Series) -> str:
        same, n = open_state(ft, x["entry_time"], x["pair"])
        if same:
            return "FT already in a position on this pair"
        if n >= mx:
            return f"FT at max_open_trades ({mx})"
        if any(a <= x["entry_time"] < b for a, b in cds):
            return "FT consecutive-loss cooldown (reconstructed)"
        return "other (daily-loss limit / risk-engine / signal timing)"

    members = members_all

    def why_ft_only(x: pd.Series) -> str:
        tol = pd.Timedelta(minutes=TF_MIN.get(x["tf"], 240))
        offered = any(((m["pair"] == x["pair"]) & ((m["entry_time"] - x["entry_time"]).abs() <= tol)).any() for m in members.values())
        if offered:
            same, n = open_state(rs, x["entry_time"], x["pair"])
            if same:
                return "offered by a member; research portfolio skipped it (pair occupied)"
            if n >= mx:
                return f"offered by a member; research portfolio skipped it ({mx} open)"
            return "offered by a member; research portfolio skipped it (other)"
        if any(open_state(m, x["entry_time"], x["pair"])[0] for m in members.values()):
            return ("never offered: the member's standalone run was still in an earlier trade on this pair that Freqtrade "
                    "did not take (blocked in the portfolio or by the risk engine), so Freqtrade took the later signal")
        return "never offered by a member (signal/timing difference)"

    def groups(df: pd.DataFrame, fn: Any) -> dict[str, Any]:
        if not len(df):
            return {}
        lab = df.apply(fn, axis=1)
        return {k: {"n": int((lab == k).sum()), "mean_ret_net": float(df.loc[lab == k, "ret_net"].mean()),
                    "by_tf": {str(t): int(v) for t, v in df.loc[lab == k, "tf"].value_counts().items()}} for k in sorted(set(lab))}

    reason_map = {"stop_loss": "stop", "strategy_exit_signal": "signal", "trailing_exit": "signal(trailing)", "time_limit": "time"}
    xt = pd.crosstab(rs.loc[mi, "reason"].to_numpy(), ft.loc[mj, "exit_reason"].map(reason_map).fillna(ft.loc[mj, "exit_reason"]).to_numpy())
    trail = ft.loc[mj, "exit_reason"].to_numpy() == "trailing_exit"
    r_r, f_r = float(rs["r"].mean()), float(ft["r"].mean())
    return {
        "reported": {k: rep[k] for k in ("research_trades", "freqtrade_trades", "matched_within_one_bar", "matched_share", "mean_ratio", "passed")},
        "reproduced": {"ft_mean_matches": abs(f_all - rep["freqtrade_mean_ret"]) < 1e-12, "research_mean_matches": abs(r_all - rep["research_mean_ret"]) < 1e-12,
                       "any_match_count": any_match_count(rs, ft), "any_match_matches": any_match_count(rs, ft) == rep["matched_within_one_bar"],
                       "ft_expectancy_r_matches": abs(f_r - (R3["candidates"][cid]["freqtrade"] or {}).get("expectancy_r", np.nan)) < 1e-12},
        "one_to_one": {"matched": len(pairs), "matched_share_of_research": len(pairs) / len(rs), "research_only": int(len(ro)), "ft_only": int(len(fo)),
                       "ft_only_share_of_ft": len(fo) / len(ft)},
        "means": {"research_all": r_all, "research_matched": r_m, "ft_matched": f_m, "ft_all": f_all,
                  "research_only": float(ro["ret_net"].mean()) if len(ro) else None, "ft_only": float(fo["ret_net"].mean()) if len(fo) else None},
        "ratio": f_all / r_all,
        "decomposition_of_ratio_minus_1": {"drop_research_only_trades": (r_m - r_all) / r_all, "matched_trade_return_difference": (f_m - r_m) / r_all,
                                           "add_ft_only_trades": (f_all - f_m) / r_all},
        "matched_split": {"same_member_n": int(same_member.sum()), "cross_member_n": int((~same_member).sum()),
                          "same_member_mean_bp": float(paired[same_member].mean() * 1e4) if same_member.any() else None,
                          "cross_member_mean_bp": float(paired[~same_member].mean() * 1e4) if (~same_member).any() else None,
                          "same_member_effect_on_ratio": float(paired[same_member].sum() / n_m / r_all),
                          "cross_member_effect_on_ratio": float(paired[~same_member].sum() / n_m / r_all)},
        "research_trades_found_in_member_lists": subset,
        "matched_paired_diff": {"mean_bp": float(paired.mean() * 1e4), "median_bp": float(np.median(paired) * 1e4),
                                "share_abs_lt_1bp": float((np.abs(paired) < 1e-4).mean()),
                                "trailing_exit_n": int(trail.sum()), "trailing_exit_mean_bp": float(paired[trail].mean() * 1e4) if trail.any() else None,
                                "other_exits_mean_bp": float(paired[~trail].mean() * 1e4) if (~trail).any() else None,
                                "by_research_reason": {str(k): {"n": int(len(v)), "mean_bp": float(v.mean() * 1e4)}
                                                       for k, v in pd.Series(paired).groupby(rs.loc[mi, "reason"].to_numpy())}},
        "matched_stop_distance_diff_bp_median": float(np.median((ft.loc[mj, "stop_frac"].to_numpy() - rs.loc[mi, "stop_frac"].to_numpy()) * 1e4)),
        "exit_reason_crosstab_matched": {str(a): {str(b): int(v) for b, v in row.items() if v} for a, row in xt.iterrows()},
        "by_tf": by_tf, "ft_mean_at_research_tf_mix": mix_adj, "ratio_at_research_tf_mix": mix_adj / r_all,
        "mix_effect_on_ratio": (f_all - mix_adj) / r_all,
        "ratio_on_sized_r": f_r / r_r if r_r else None,
        "research_only_attribution": groups(ro, why_research_only), "ft_only_attribution": groups(fo, why_ft_only),
        "ft_constraints": {"max_open_trades": mx, "consecutive_loss_limit": rk.get("consecutive_loss_limit"),
                           "cooldown_minutes": rk.get("cooldown_minutes"), "daily_loss_limit_frac": rk.get("daily_loss_limit_frac"),
                           "reconstructed_cooldowns": len(cds)},
        "research_constraints": "portfolio: earliest entry first, ties by member priority, one position per pair, <= 2 open, open risk <= 1% "
                                "(engine_v3.combine_portfolio); no consecutive-loss cooldown or daily-loss limit",
    }


def parity_all() -> dict[str, Any]:
    out = {}
    for cid in CIDS:
        p = parity_one(cid)
        rep = p["reported"]
        dev = abs(rep["mean_ratio"] - 1)
        p["material"] = {"ratio_dev": dev, "matched_share": rep["matched_share"],
                         "flag": bool(dev > MATERIAL["ratio_dev"] or rep["matched_share"] < MATERIAL["min_matched_share"]),
                         "reasons": [r for r, c in ((f"|ratio-1|={dev:.3f} > 0.10", dev > MATERIAL["ratio_dev"]),
                                                    (f"matched {rep['matched_share']:.3f} < 0.95", rep["matched_share"] < MATERIAL["min_matched_share"])) if c]}
        p["threshold_view"] = {"current_one_sided_pass": rep["passed"],
                               "two_sided_0.30_and_0.80": bool(dev <= 0.30 and rep["matched_share"] >= 0.80),
                               "two_sided_0.10_and_0.95": bool(dev <= 0.10 and rep["matched_share"] >= 0.95),
                               "status": R3["candidates"][cid]["status"]}
        out[cid] = p
    return out


# ----------------------------------------------------------------------------------------------- (e) dominance
def dominance(x: np.ndarray) -> dict[str, Any]:
    x = np.sort(np.asarray(x, dtype=float))[::-1]
    tot = float(x.sum())

    def pf(y: np.ndarray) -> float | None:
        loss = -float(y[y < 0].sum())
        return float(y[y > 0].sum()) / loss if loss > 0 else None

    out: dict[str, Any] = {"n": int(len(x)), "net": tot, "expectancy": float(x.mean()), "profit_factor": pf(x)}
    for k in (1, 5, 10):
        out[f"top{k}_share_of_net"] = float(x[:k].sum()) / tot if tot > 0 else None
    for k in (5, 10):
        y = x[k:]
        out[f"expectancy_ex_top{k}"] = float(y.mean())
        out[f"profit_factor_ex_top{k}"] = pf(y)
        out[f"net_ex_top{k}"] = float(y.sum())
    return out


def dominance_all() -> dict[str, Any]:
    out: dict[str, Any] = {"v3_research_r": {}, "v3_freqtrade_r": {}, "v3_freqtrade_usdt": {}, "v2_experiment_sources_r": {}}
    for cid in CIDS:
        out["v3_research_r"][cid] = dominance(research_trades(cid)["r"].to_numpy())
        ft = ft_frame(cid)
        out["v3_freqtrade_r"][cid] = dominance(ft["r"].to_numpy())
        out["v3_freqtrade_usdt"][cid] = dominance(ft["profit_abs"].to_numpy())
    diag = json.loads((ROOT / "reports" / "research_v3" / "diagnostics.json").read_text())
    for exp, cid in EXPERIMENT_SOURCES.items():
        if cid in CIDS:
            continue
        d = dominance(pd.read_parquet(V2C / "trades" / f"{safe(cid)}.parquet")["r"].to_numpy())
        stored = (diag.get(cid) or {}).get("concentration") or {}
        d["experiment"] = exp
        d["matches_v3_diagnostics"] = bool(stored) and abs(stored["top5_share_of_net"] - d["top5_share_of_net"]) < 1e-9 \
            and abs(stored["expectancy_without_top5"] - d["expectancy_ex_top5"]) < 1e-12
        out["v2_experiment_sources_r"][cid] = d
    return out


# ----------------------------------------------------------------------------------------------- (f) uncertainty
def uncertainty(mt: dict[str, Any], dsr: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {"candidates": {}}
    sets = {}
    for cid in CIDS:
        t = research_trades(cid).sort_values("exit_time")
        x = t["r"].to_numpy()
        n = len(x)
        rho = float(np.corrcoef(x[:-1], x[1:])[0, 1]) if n > 3 else None
        b = RS[cid]["metrics"]["bootstrap"]
        rep = bootstrap_mean(x, int(BOOT3["block"]), int(BOOT3["n"]), int(BOOT3["seed"]))
        sr = dsr["candidates"][cid]["sr"]
        g3, g4 = float(sps.skew(x)), float(sps.kurtosis(x, fisher=False))
        se = math.sqrt(max(1e-12, 1 - g3 * sr + (g4 - 1) / 4 * sr**2) / (n - 1))
        c = R3["candidates"][cid]
        out["candidates"][cid] = {
            "trades": n, "mean_r": float(x.mean()), "bootstrap_ci95_mean_r": [b["ci_lo"], b["ci_hi"]],
            "bootstrap_p_research": b["p_value"], "bootstrap_reproduced": abs(rep["p_value"] - b["p_value"]) < 1e-15,
            "p_freqtrade": (c["freqtrade"] or {}).get("raw_p"), "holm_p": c["holm_p"],
            "per_trade_sharpe": sr, "per_trade_sharpe_se": se, "per_trade_sharpe_95ci": [sr - 1.96 * se, sr + 1.96 * se],
            "dsr_sr0": dsr["candidates"][cid]["sr0"], "dsr_prob": dsr["candidates"][cid]["dsr_prob"],
            "lag1_autocorr_r": rho, "effective_n_lag1": n * (1 - rho) / (1 + rho) if rho is not None and rho > 0 else n,
            "skew": g3, "kurtosis": g4, "status": c["status"],
            "failed_checks_research": [k for k, v in (c["research"]["checks"] or {}).items() if v in (False, "False")],
            "failed_checks_freqtrade": [k for k, v in ((c["freqtrade"] or {}).get("checks") or {}).items() if v in (False, "False")],
            "parity_passed": (c.get("parity") or {}).get("passed"),
        }
        sets[cid] = set(zip(t["pair"], t["entry_time"], strict=True))
    v2bo = pd.read_parquet(V2C / "trades" / "C_breakout@4h.parquet")
    sets["V2:C_breakout@4h"] = set(zip(v2bo["pair"], v2bo["entry_time"], strict=True))
    names = list(sets)
    out["trade_overlap_share_of_row"] = {a: {b: len(sets[a] & sets[b]) / len(sets[a]) for b in names} for a in names}
    out["monte_carlo_bo_v3_4h"] = mt["bo_v3_4h_monte_carlo"]
    return out


# ----------------------------------------------------------------------------------------------- defects / limitations
def findings(mt: dict[str, Any], par: dict[str, Any]) -> dict[str, Any]:
    s1 = next(s for s in mt["scenarios"] if s["scenario"] == "S1_untested_as_p1")
    s0 = next(s for s in mt["scenarios"] if s["scenario"] == "S0_registered")
    flips = [c for c in CIDS if (s0["holm_p"][c] < 0.05) != (s1["holm_p"][c] < 0.05)]
    v2p = v2_pvalues()
    a_reg, a_one = holm(v2p), holm({k: (1.0 if v is None else v) for k, v in v2p.items()})
    v2_flips = [c for c in v2p if a_reg[c] is not None and (a_reg[c] < 0.05) != (a_one[c] < 0.05)]
    v2_min = min(v for v in a_reg.values() if v is not None)
    defects = [{
        "id": "D1", "title": f"Holm family size reported as {mt['reported_family_size']} but the Holm multiplier is {mt['m_effective_in_holm']}",
        "where": "backend/trademind/research/stats_v2.py:43-52 (holm() drops None p-values); scripts/research_v3.py:363 (assert len(raw_p) == m_total) "
                 "and :400 ('holm_family_size' = len(raw_p)) -> reports/research_v3/results.json; the same applies to V2 gates.json "
                 f"(71 candidates, Holm multiplier {sum(v is not None for v in v2p.values())})",
        "detail": f"{len(mt['untested_without_p'])} V2 candidates have no p-value (0-11 trades: {', '.join(mt['untested_without_p'])}). holm() ranks only "
                  f"non-None p-values, so the effective m is {mt['m_effective_in_holm']} (BO_V3@4h: 61 x 0.00049995 = 0.0305), while results.json, "
                  "V3 reports and the protocol text say m = 77. The assertion counts dictionary keys, not tested hypotheses.",
        "impact": f"Counting the untested candidates with p = 1 (m = 77) gives BO_V3@4h Holm p = {s1['holm_p']['BO_V3@4h']:.4f} (registered {s0['holm_p']['BO_V3@4h']:.4f}); "
                  f"V3 Holm-check outcomes that would flip at alpha 0.05: {flips or 'none'}; V2 flips: {v2_flips or 'none'} (smallest V2 Holm p "
                  f"{v2_min:.3f}). No candidate status changes (BO_V3@4h stays INCONCLUSIVE on sample size and DSR; all others FAIL for other reasons). "
                  "Excluding untestable hypotheses is statistically defensible (they cannot be falsely rejected), so this is a reporting/consistency "
                  "defect, not an error in a status; the reports should state m = 61 (V2: 55) or count untested candidates explicitly.",
        "status_change": False}]
    pv = par["PORT_V3"]
    never = {k: v for k, v in pv["ft_only_attribution"].items() if k.startswith("never offered: the member")}
    never_n = sum(v["n"] for v in never.values())
    tot_never = sum(v["n"] for c, p in par.items() if RS[c].get("members") for k, v in p["ft_only_attribution"].items()
                    if k.startswith("never offered: the member"))
    limitations = [
        {"id": "L1", "title": "Parity matching is not one-to-one",
         "detail": "scripts/research_v3.py:295-311 counts a research entry as matched if ANY Freqtrade entry on the pair is within one bar; one "
                   "Freqtrade trade can match several research trades and Freqtrade-only trades are never counted. One-to-one shares: " + ", ".join(
                       f"{c} {par[c]['one_to_one']['matched_share_of_research']:.3f} (reported {par[c]['reported']['matched_share']:.3f})" for c in CIDS) + "."},
        {"id": "L2", "title": "Parity ratio is one-sided and mixes trade sets",
         "detail": "ratio = mean(Freqtrade ret_net) / mean(research ret_net) over different trade sets with different member/timeframe mixes; "
                   "FT >> research passes (PORT_V3 1.39). It does not compare matched trades and ignores Freqtrade-only trades."},
        {"id": "L3", "title": "Unsized returns in the parity ratio vs sized returns in the tests",
         "detail": "The p-values, DSR and expectancy use sized r; the parity ratio uses unsized ret_net. Ratios on r: " + ", ".join(
             f"{c} {par[c]['ratio_on_sized_r']:.3f}" for c in CIDS) + "."},
        {"id": "L4", "title": "PROTOCOL_CHANGES #4 wording ('development + holdout combined')",
         "detail": "V1 wording only; no holdout trades exist (reports/HOLDOUT_INTEGRITY.md section 7)."},
        {"id": "L5", "title": "Research portfolio simulator cannot re-offer signals (path dependence)",
         "detail": "backend/trademind/research_v3/engine_v3.py:129-154 (combine_portfolio) filters each member's STANDALONE trade list. When a "
                   "member trade is blocked in the portfolio, the member's later signals that its standalone run skipped (because it was still in the "
                   "blocked trade) are never offered; a live engine (Freqtrade) takes them. Freqtrade-only trades of this kind in the 4 portfolios: "
                   f"{tot_never} (PORT_V3: {never_n}). Members also differ at simultaneous signals (research priority vs Freqtrade order): PORT_V3 "
                   f"{pv['matched_split']['cross_member_n']} matched trades with a different member. The simulator does what its pre-registered docstring "
                   "says, so this is a modelling limitation, not a code defect; it makes the research-side portfolio results path-dependent "
                   "approximations and explains most portfolio parity gaps (section b)."},
        {"id": "L6", "title": "Costs differ slightly between engines",
         "detail": "Research stop exits pay an extra 0.05% adverse slippage (config/research_v2.json stop_extra_slippage) that the Freqtrade "
                   "backtest (--fee 0.0015 only) does not; matched stop exits are ~+5 bp better in Freqtrade for BO_V3 "
                   f"({f(par['BO_V3@1h']['matched_paired_diff']['by_research_reason'].get('stop', {}).get('mean_bp'), 2)} bp / "
                   f"{f(par['BO_V3@4h']['matched_paired_diff']['by_research_reason'].get('stop', {}).get('mean_bp'), 2)} bp for BO_V3@1h / @4h). "
                   "V2-member portfolios show larger matched gaps on stop and time exits (see paired-diff columns); those were not decomposed further."},
    ]
    return {"defects": defects, "limitations": limitations}


# ----------------------------------------------------------------------------------------------- markdown
def md(r: dict[str, Any]) -> str:
    mt, dsr, par, dom, unc, fd = r["multiple_testing"], r["dsr"], r["parity"], r["dominance"], r["uncertainty"], r["findings"]
    L = ["# V4 evidence audit (V4 section 6)", "",
         "Generated by `scripts/v4_evidence_audit.py` from existing development-period outputs only (no research re-run, no candles "
         "loaded, nothing tuned). Evidence: `reports/research_v4/evidence_audit.json`. All returns below are historical "
         "development-period figures, not expected future returns.", "",
         "## Reproduction checks", "",
         f"- V3 Holm p-values recomputed from cached raw p-values: {all(v['match'] for v in mt['reproduction']['v3_holm_from_cached_p'].values())}; "
         f"V2 gates Holm reproduced: {mt['reproduction']['v2_gates_holm_reproduced']}.",
         f"- DSR (SR0, probability) reproduced for all 6 V3 candidates: {all(v['reproduces_stored'] for v in dsr['candidates'].values())}; "
         f"trial counts {dsr['counts']} (formula check {dsr['count_check']}).",
         "- Research bootstrap p reproduced (block 10, n 10000, seed 23): "
         f"{all(v['bootstrap_reproduced'] for v in unc['candidates'].values())}. Freqtrade mean ret_net, expectancy_r and the registered match "
         f"count reproduced: {all(p['reproduced']['ft_mean_matches'] and p['reproduced']['ft_expectancy_r_matches'] and p['reproduced']['any_match_matches'] for p in par.values())}.", "",
         "## (a) Holm m = 77 vs DSR N = 301", "",
         "- **Hypotheses (Holm)** are candidate *procedures* evaluated out-of-sample once each: 71 V2 candidates + 6 V3 candidates. Each is a "
         "complete walk-forward procedure (grid + selection rule), so it is one test of 'this procedure has positive expectancy'.",
         "- **Trials (DSR)** are every *configuration* whose performance was looked at during selection: "
         f"{P3['trial_count_for_dsr']}. DSR asks whether the best Sharpe is larger than the maximum expected from that many unskilled tries; "
         f"only trials with >= 30 trades enter the dispersion ({dsr['counts']['in_dispersion_ge_30_trades']} of them).",
         f"- **Discrepancy**: {len(mt['untested_without_p'])} V2 candidates have no p-value, and holm() ignores them, so the Holm multiplier is "
         f"**{mt['m_effective_in_holm']}**, not {mt['reported_family_size']} (see Defect D1).", "",
         "| Scenario | m | BO_V3@4h Holm p | BO_V3@1h | PORT_V3 | < 0.05 |", "|---|---|---|---|---|---|"]
    for s in mt["scenarios"]:
        h = s["holm_p"]
        L.append(f"| {s['scenario']}: {s['description']} | {s['m_effective']} | {f(h.get('BO_V3@4h'), 4)} | {f(h.get('BO_V3@1h'), 4)} | "
                 f"{f(h.get('PORT_V3'), 4)} | {s['BO_V3@4h_below_0.05']} |")
    mc = mt["bo_v3_4h_monte_carlo"]
    L += ["", f"Monte Carlo resolution: BO_V3@4h raw p = {mc['raw_p']:.6f} = (1 + {mc['null_exceedances']}) / {mc['n_boot'] + 1} "
          f"(floor {mc['p_floor']:.6f}). 95% Monte Carlo interval for p: {f(mc['p_95ci_monte_carlo'][0], 3)}..{f(mc['p_95ci_monte_carlo'][1], 3)}; "
          f"Holm p at m = {mt['m_effective_in_holm']}: {mc['holm_p_95ci_at_m_effective'][0]:.3f}..{mc['holm_p_95ci_at_m_effective'][1]:.3f}; at m = 77: "
          f"{mc['holm_p_95ci_at_m77'][0]:.3f}..{mc['holm_p_95ci_at_m77'][1]:.3f}. V2 p-values used n = {mt['bootstrap_resolution']['v2_n_boot']} "
          f"(floor {mt['bootstrap_resolution']['v2_p_floor']:.5f}).", "",
          "DSR sensitivity for BO_V3@4h (per-trade Sharpe " + f(dsr["candidates"]["BO_V3@4h"]["sr"], 3) + "): " + "; ".join(
              f"{k}: SR0 {v['sr0']:.3f}, DSR {v['dsr_prob']:.2g}" for k, v in dsr["bo_v3_4h_sensitivity"].items()) +
          f". DSR >= 0.95 would require at most {dsr['bo_v3_4h_max_trials_for_dsr_pass']} trials; SR > SR0 at most "
          f"{dsr['bo_v3_4h_max_trials_for_sr_above_sr0']} trials (actual 301).", "",
          "Research attempts and whether they are counted:", "",
          "| Attempt | n | In Holm | In DSR N | Assessment |", "|---|---|---|---|---|"]
    for a in r["attempts_inventory"]:
        L.append(f"| {a['attempt']} | {a['n'] if a['n'] is not None else '-'} | {a['holm']} | {a['dsr_n']} | {a['verdict']} |")
    L += ["", "No plausible addition (V1 strategies, V2 baseline, signal study) changes a status: BO_V3@4h's Holm p stays below 0.05 in "
          "S0-S5 but is above 0.05 if every DSR trial were a hypothesis (S6) or near the upper end of its Monte Carlo interval at m = 77; "
          "its status is decided by the sample-size (143 < 200) and DSR gates anyway.", "",
          "## (b) Why simulator-vs-Freqtrade ratios reach 1.39", "",
          "Sequential decomposition of (ratio - 1) using one-to-one matching on pair and entry time within one bar: drop research-only trades, "
          "then replace matched research returns by their Freqtrade returns, then add Freqtrade-only trades.", "",
          "| Candidate | Ratio | Research-only | Matched: same member | Matched: other member (n) | FT-only | Matched 1:1 | R-only / FT-only n | "
          "Stop-exit paired bp | TF-mix effect | Ratio on sized r |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for c, p in par.items():
        d, s = p["decomposition_of_ratio_minus_1"], p["matched_split"]
        L.append(f"| {c} | {p['ratio']:.3f} | {d['drop_research_only_trades']:+.3f} | {s['same_member_effect_on_ratio']:+.3f} | "
                 f"{s['cross_member_effect_on_ratio']:+.3f} ({s['cross_member_n']}) | "
                 f"{d['add_ft_only_trades']:+.3f} | {p['one_to_one']['matched']}/{p['reported']['research_trades']} | "
                 f"{p['one_to_one']['research_only']} / {p['one_to_one']['ft_only']} | "
                 f"{f(p['matched_paired_diff']['by_research_reason'].get('stop', {}).get('mean_bp'), 2)} | "
                 f"{p['mix_effect_on_ratio']:+.3f} | {f(p['ratio_on_sized_r'])} |")
    L += ["", "Columns 3-6 add up to ratio - 1. Research portfolio trades found in their members' standalone lists: " + ", ".join(
        f"{c} {p['research_trades_found_in_member_lists']:.3f}" for c, p in par.items()) + "."]
    pv = par["PORT_V3"]
    L += ["", "PORT_V3 by member timeframe:", "", "| TF | Research n | Research mean | FT n | FT mean | Research-only n | FT-only n |", "|---|---|---|---|---|---|---|"]
    for tf, x in pv["by_tf"].items():
        L.append(f"| {tf} | {x['research_n']} | {pct(x['research_mean'], 2)} | {x['ft_n']} | {pct(x['ft_mean'], 2)} | {x['research_only_n']} | {x['ft_only_n']} |")
    L += ["", "PORT_V3 unmatched-trade attribution (approximate; reconstructed from exported trades):", ""]
    for side, key in (("Research-only", "research_only_attribution"), ("Freqtrade-only", "ft_only_attribution")):
        for k, v in pv[key].items():
            L.append(f"- {side}: {k}: {v['n']} trades, mean {pct(v['mean_ret_net'], 2)}, by tf {v['by_tf']}")
    L += ["", f"Matched PORT_V3 trades: paired difference mean {pv['matched_paired_diff']['mean_bp']:+.1f} bp, median "
          f"{pv['matched_paired_diff']['median_bp']:+.1f} bp, {pct(pv['matched_paired_diff']['share_abs_lt_1bp'])} within 1 bp; "
          f"trailing exits {pv['matched_paired_diff']['trailing_exit_n']} (mean {f(pv['matched_paired_diff']['trailing_exit_mean_bp'], 2)} bp); "
          f"stop distance median diff {pv['matched_stop_distance_diff_bp_median']:+.2f} bp.", "",
          "**Explanation (PORT_V3, 1.39).** Same-member matched trades are near-identical (same entry candle, same stop; research 'signal' "
          "exits = Freqtrade strategy_exit_signal or trailing_exit; trailing exits differ by ~0 bp); research stop exits carry 5 bp extra "
          "slippage (L6), worth "
          f"{pv['matched_split']['same_member_effect_on_ratio']:+.3f} of the ratio. The rest comes from WHICH trades each engine takes, and the "
          f"4h member's trades are much larger than the 1h member's ({pct(pv['by_tf']['4h']['research_mean'], 2)} vs "
          f"{pct(pv['by_tf']['1h']['research_mean'], 2)} per trade in research). Freqtrade takes {pv['by_tf']['4h']['ft_n']} 4h trades vs "
          f"{pv['by_tf']['4h']['research_n']} in research: (1) the research portfolio only filters each member's standalone trade list, so when a "
          "4h trade is blocked, the 4h member's later breakouts that its standalone run skipped are never offered, while Freqtrade takes them "
          "(FT-only 'never offered' trades, and "
          f"{pv['matched_split']['cross_member_n']} same-candle trades where Freqtrade holds the 4h member and research the 1h member: "
          f"{pv['matched_split']['cross_member_effect_on_ratio']:+.3f}); (2) Freqtrade's extra positions then block research 1h trades on the same "
          "pair (research-only, mean negative), and its consecutive-loss cooldown (3 losses -> 24 h; not modelled in research) removes further "
          "1h trades. Net: a member-mix / path-dependence effect (TF-mix effect "
          f"{pv['mix_effect_on_ratio']:+.3f}), not better execution. On sized r (what the tests use) the PORT_V3 ratio is "
          f"{f(pv['ratio_on_sized_r'])}. The other portfolios show the same mechanisms in different proportions; BO_V3@4h matches 143/143.", "",
          "## (c) Material execution differences", "",
          "Definition: |ratio - 1| > 0.10 or matched share < 0.95.", "",
          "| Candidate | Ratio | Matched share (registered rule) | Matched share 1:1 | FT-only share of FT | Material | Why |", "|---|---|---|---|---|---|---|"]
    for c, p in par.items():
        L.append(f"| {c} | {p['reported']['mean_ratio']:.3f} | {p['reported']['matched_share']:.3f} | {p['one_to_one']['matched_share_of_research']:.3f} | "
                 f"{p['one_to_one']['ft_only_share_of_ft']:.3f} | {p['material']['flag']} | {'; '.join(p['material']['reasons']) or '-'} |")
    L += ["", "## (d) Is the parity threshold appropriate?", "",
          "The registered rule (Freqtrade mean >= 70% of research and >= 80% of research entries matched) is one-sided: it guards against the "
          "production path under-performing, but it does not flag Freqtrade >> research (PORT_V3 1.39 passed), uses any-match rather than "
          "one-to-one matching, ignores Freqtrade-only trades and compares unsized means of different trade sets.", "",
          "| Candidate | Current rule | Two-sided 0.30 / 0.80 | Two-sided 0.10 / 0.95 | Status (unchanged) |", "|---|---|---|---|---|"]
    for c, p in par.items():
        t = p["threshold_view"]
        L.append(f"| {c} | {t['current_one_sided_pass']} | {t['two_sided_0.30_and_0.80']} | {t['two_sided_0.10_and_0.95']} | {t['status']} |")
    L += ["", "**Recommendation for a FUTURE protocol version only (not applied; no status or gate changes now):** one-to-one matching; "
          "two-sided tolerance on the matched-trade paired mean difference (e.g. |mean diff| <= 10 bp and |ratio - 1| <= 0.10 on sized r); "
          "research-only and Freqtrade-only shares each <= 5%; the ratio computed on the same member/timeframe mix; and the Freqtrade risk "
          "engine's cooldown and daily-loss rules modelled in the research portfolio (or the parity run with them disabled) so differences are "
          "attributable. Any adoption must be a new pre-registered version recorded in PROTOCOL_CHANGES.md before new evidence is seen.", "",
          "## (e) Top-winning-trade dominance (descriptive)", "",
          "| Strategy (engine, unit) | n | Net | Top1 | Top5 | Top10 | Exp. | PF | Exp. ex-top5 | PF ex-top5 | Net ex-top5 |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    rows = [(f"{c} (research, r)", d) for c, d in dom["v3_research_r"].items()]
    rows += [(f"{c} (Freqtrade, r)", d) for c, d in dom["v3_freqtrade_r"].items()]
    rows += [(f"{c} (Freqtrade, USDT)", d) for c, d in dom["v3_freqtrade_usdt"].items()]
    rows += [(f"{c} (V2 research, r; {d['experiment']})", d) for c, d in dom["v2_experiment_sources_r"].items()]
    for name, d in rows:
        L.append(f"| {name} | {d['n']} | {f(d['net'])} | {pct(d['top1_share_of_net'])} | {pct(d['top5_share_of_net'])} | {pct(d['top10_share_of_net'])} | "
                 f"{f(d['expectancy'])} | {f(d['profit_factor'], 2)} | {f(d['expectancy_ex_top5'])} | {f(d['profit_factor_ex_top5'], 2)} | {f(d['net_ex_top5'])} |")
    bo = dom["v3_research_r"]["BO_V3@4h"]
    L += ["", f"BO_V3@4h: the 5 best of {bo['n']} trades ({100 * 5 / bo['n']:.1f}% of trades) carry {pct(bo['top5_share_of_net'])} of net; the 10 best "
          f"carry {pct(bo['top10_share_of_net'])}. Without the top 5, expectancy falls from {f(bo['expectancy'])} to {f(bo['expectancy_ex_top5'])} "
          f"and PF from {f(bo['profit_factor'], 2)} to {f(bo['profit_factor_ex_top5'], 2)}. Breakout edges are by construction right-tail "
          "dependent; a forward sample that misses a few large trends can show no edge. V2 dominance figures match "
          f"reports/research_v3/diagnostics.json: {all(d['matches_v3_diagnostics'] for d in dom['v2_experiment_sources_r'].values() if 'matches_v3_diagnostics' in d)}.", "",
          "## (f) Was statistical uncertainty represented correctly?", "",
          "| Candidate | n | Mean r | 95% CI (block bootstrap) | p research / FT | Holm p | Sharpe/trade (95% CI) | SR0 | DSR | lag-1 rho | Status |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for c, x in unc["candidates"].items():
        L.append(f"| {c} | {x['trades']} | {f(x['mean_r'])} | {f(x['bootstrap_ci95_mean_r'][0])}..{f(x['bootstrap_ci95_mean_r'][1])} | "
                 f"{f(x['bootstrap_p_research'], 2)} / {f(x['p_freqtrade'], 2)} | {f(x['holm_p'], 3)} | {x['per_trade_sharpe']:.3f} "
                 f"({x['per_trade_sharpe_95ci'][0]:.2f}..{x['per_trade_sharpe_95ci'][1]:.2f}) | {x['dsr_sr0']:.3f} | {x['dsr_prob']:.2g} | "
                 f"{f(x['lag1_autocorr_r'], 2)} | {x['status']} |")
    ov = unc["trade_overlap_share_of_row"]
    L += ["", "Dependence between candidates (share of the row's research entries that also occur in the column):", "",
          "| | " + " | ".join(ov) + " |", "|---" * (len(ov) + 1) + "|"]
    for a, row in ov.items():
        L.append(f"| {a} | " + " | ".join(f"{v:.2f}" for v in row.values()) + " |")
    bo = unc["candidates"]["BO_V3@4h"]
    rhos = [x["lag1_autocorr_r"] for x in unc["candidates"].values() if x["lag1_autocorr_r"] is not None]
    L += ["", "Assessment:",
          f"- Serial dependence: lag-1 autocorrelation of sized r is {min(rhos):.2f}..{max(rhos):.2f} (exit-time order); for BO_V3@4h "
          f"{bo['lag1_autocorr_r']:.2f}, i.e. an AR(1) effective n of about {bo['effective_n_lag1']:.0f} of {bo['trades']}. The circular block "
          "bootstrap (block 10 trades) preserves this short-range dependence, so its CIs and p-values account for it. The per-trade Sharpe CI "
          "shown and the DSR formula assume independent trades and are therefore somewhat optimistic; DSR fails by a wide margin anyway.",
          "- CIs are percentile CIs of the mean of sized r over the development period (research_side.json metrics.bootstrap).",
          "- Per-trade Sharpe and DSR are computed on the same sized r; the DSR de-noising (#8) is pre-registered. With SR0 = 0.528 no V3 "
          "candidate comes close (BO_V3@4h SR 0.272, 95% CI shown).",
          "- Candidates are strongly dependent (BO_V3@4h is a refinement of V2 C_breakout@4h and a member of PORT_V3). Holm controls the "
          "family-wise error under ANY dependence, so it remains valid (conservative under positive dependence); it does not correct for the "
          "adaptive choice of V3 candidates after seeing V2 diagnostics on the same development data - DSR and the prospective test address that.",
          "- p-value floor 1/10001 is handled correctly ((1 + exceedances)/(n + 1)); BO_V3@4h's p rests on 4 exceedances, so its Monte Carlo "
          "uncertainty is material (section a).",
          f"- Small sample: BO_V3@4h has {unc['candidates']['BO_V3@4h']['trades']} trades (< 200 minimum); its CI excludes 0 but is wide in "
          "relative terms, and the edge depends on a handful of trades (section e).",
          "- **Corrected p = 0.030 alone does not establish profitability.** It is one gate among several; BO_V3@4h fails the sample-size and "
          "deflated-Sharpe gates, its p carries Monte Carlo and selection uncertainty, its net is concentrated in a few trades, and it is "
          "development-period evidence only. Profitability can only be supported by the pre-registered prospective test.", "",
          "## Defects found", ""]
    for d in fd["defects"]:
        L += [f"- **{d['id']} {d['title']}** ({d['where']}). {d['detail']} Impact: {d['impact']}"]
    L += ["", "## Methodology limitations (not code defects)", ""] + [f"- **{x['id']} {x['title']}**: {x['detail']}" for x in fd["limitations"]] + [""]
    return "\n".join(L)


def main() -> int:
    mt = multiple_testing()
    dsr = dsr_audit()
    par = parity_all()
    r: dict[str, Any] = {"inputs": ["reports/research_v2/gates.json", "reports/research_v2/signal_study.json", "reports/research_v2/feature_analysis.json",
                                    "reports/research_v3/results.json", "reports/research_v3/research_side.json", "reports/research_v3/parity.json",
                                    "reports/research_v3/diagnostics.json", "reports/research_metrics.json", "user_data/research_cache/v2",
                                    "user_data/research_cache/v3/trades", "reports/runs/v3_ft/*/results"],
                         "multiple_testing": mt, "dsr": dsr, "attempts_inventory": attempts_inventory(mt, dsr), "parity": par,
                         "dominance": dominance_all(), "uncertainty": uncertainty(mt, dsr)}
    r["findings"] = findings(mt, par)
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(r, indent=2, default=str) + "\n")
    OUT_MD.write_text(md(r))
    print(f"wrote {OUT_JSON.relative_to(ROOT)} and {OUT_MD.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
