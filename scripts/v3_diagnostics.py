#!/usr/bin/env python3
"""V3 Phase 2: diagnose why the four promising V2 candidates failed (reads cached V2 results; no new hypothesis tests).

Output: reports/V3_FAILURE_DIAGNOSTICS.md + reports/research_v3/diagnostics.json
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

from trademind.research.simulator import CostModel, reprice, sized_return  # noqa: E402
from trademind.research.stats_v2 import bootstrap_mean  # noqa: E402

CACHE = ROOT / "user_data" / "research_cache" / "v2"
GATES = json.loads((ROOT / "reports" / "research_v2" / "gates.json").read_text())
CANDIDATES = ["C_breakout@1h", "C_breakout@4h", "ADAPTIVE@4h", "D_momentum@4h"]
BASE = CostModel(0.0015, 0.0005)
DEV0, DEV1 = pd.Timestamp("2019-01-01", tz="UTC"), pd.Timestamp("2025-06-01", tz="UTC")
M_TOTAL_V3 = None  # filled from the V3 protocol if present


def safe(s: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_.@+" else "_" for ch in s)


def pct(x: Any, nd: int = 2) -> str:
    return "—" if x is None or (isinstance(x, float) and not math.isfinite(x)) else f"{x * 100:.{nd}f}%"


def bp(x: Any) -> str:
    return "—" if x is None else f"{x * 1e4:.2f}"


def pf(r: np.ndarray) -> float | None:
    gl = -r[r < 0].sum()
    return None if gl == 0 else float(r[r > 0].sum() / gl)


def eff_n(r: np.ndarray) -> float:
    if len(r) < 3:
        return float(len(r))
    rho = float(np.corrcoef(r[:-1], r[1:])[0, 1])
    rho = max(min(rho, 0.95), -0.95)
    return float(len(r) * (1 - rho) / (1 + rho))


def needed_trades(r: np.ndarray, m_tests: int, alpha: float = 0.05, power: float = 0.8) -> float | None:
    mu, sd = float(r.mean()), float(r.std(ddof=1))
    if mu <= 0:
        return None
    z_a = sps.norm.ppf(1 - alpha / m_tests)  # Bonferroni bound for the smallest Holm step (conservative)
    z_b = sps.norm.ppf(power)
    return float(((z_a + z_b) * sd / mu) ** 2)


def breakeven_cost(t: pd.DataFrame) -> float | None:
    lo, hi = 0.0, 0.03
    def mean_at(c: float) -> float:
        cm = CostModel(c, BASE.stop_extra)
        return float(sized_return(reprice(t, cm), t["stop_frac"], c).mean())
    if mean_at(lo) <= 0:
        return 0.0
    if mean_at(hi) > 0:
        return None
    for _ in range(40):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if mean_at(mid) > 0 else (lo, mid)
    return lo


def config_sensitivity(cid: str) -> list[dict[str, Any]]:
    fam, tf = cid.split("@")
    if fam == "ADAPTIVE":
        return []
    rows = []
    for p in sorted((CACHE / "configs").glob(f"{fam}*@{tf}.parquet")):
        t = pd.read_parquet(p)
        t = t[(t["entry_time"] >= DEV0) & (t["entry_time"] < DEV1)]
        r = t["r"].to_numpy()
        rows.append({"config": p.stem.split("|")[1].rsplit("@", 1)[0] if "|" in p.stem else p.stem,
                     "trades": int(len(r)), "expectancy_r": float(r.mean()) if len(r) else None, "pf": pf(r) if len(r) else None,
                     "net": float(np.prod(1 + r) - 1) if len(r) else None})
    return rows


def analyse(cid: str) -> dict[str, Any]:
    res = json.loads((CACHE / "results" / f"{safe(cid)}.json").read_text())
    t = pd.read_parquet(CACHE / "trades" / f"{safe(cid)}.parquet").sort_values("exit_time").reset_index(drop=True)
    g = GATES["candidates"][cid]
    m = res["metrics"]
    r = t["r"].to_numpy()
    srt = np.sort(r)[::-1]
    total = r.sum()
    boot10k = bootstrap_mean(r, block=10, n_boot=10000, seed=17)
    conc = {}
    for k in (1, 5, 10):
        conc[f"top{k}_share_of_net"] = float(srt[:k].sum() / total) if total > 0 else None
        rest = srt[k:]
        conc[f"expectancy_without_top{k}"] = float(rest.mean())
        conc[f"pf_without_top{k}"] = pf(rest)
    k5 = max(1, int(round(len(r) * 0.05)))
    conc["top5pct_trades"] = k5
    conc["top5pct_share_of_net"] = float(srt[:k5].sum() / total) if total > 0 else None
    conc["expectancy_without_top5pct"] = float(srt[k5:].mean())
    costs = {}
    for mult in (0.0, 0.5, 1.0, 1.5, 2.0, 3.0):
        cm = CostModel(BASE.per_side * mult, BASE.stop_extra * mult)
        rr = sized_return(reprice(t, cm), t["stop_frac"], cm.per_side)
        costs[f"x{mult}"] = {"expectancy_r": float(rr.mean()), "pf": pf(rr), "net": float(np.prod(1 + rr) - 1)}
    years = {int(y): {"trades": int(len(x)), "expectancy_r": float(x["r"].mean()), "net": float(np.prod(1 + x["r"]) - 1)}
             for y, x in t.groupby(t["exit_time"].dt.year)}
    sel = res.get("selection") or []
    blocks_traded = len({b for b in t.get("block", pd.Series(dtype=str)).unique()}) if "block" in t else None
    abstained = sum(1 for s in sel if not s.get("selected")) if sel else None
    m_tests = GATES["n_candidates_tested"] + 9  # V2 candidates + V3 budget (see V3 protocol); conservative
    need = needed_trades(r, m_tests)
    span_months = (t["entry_time"].max() - t["entry_time"].min()).days / 30.44
    return {
        "id": cid, "status": g["status"], "checks": g["checks"], "trades": int(len(r)), "effective_n_lag1": eff_n(r),
        "raw_bootstrap_p_2000": (m.get("bootstrap") or {}).get("p_value"), "raw_bootstrap_p_10000": boot10k["p_value"],
        "holm_p_v2": g["holm_p"], "expectancy_ci95": [boot10k["ci_lo"], boot10k["ci_hi"]], "expectancy_r": float(r.mean()),
        "profit_factor": pf(r), "win_rate": float((r > 0).mean()), "max_drawdown": m.get("max_drawdown"),
        "net_return": m.get("net_return"), "random_p": g.get("random_p"), "dsr": g.get("dsr"),
        "by_regime": m.get("by_gate_regime"), "by_vol": m.get("by_vol_regime"), "by_pair": m.get("by_pair"),
        "by_block": m.get("by_block"), "by_year": years, "concentration": conc, "cost_sensitivity": costs,
        "breakeven_cost_per_side": breakeven_cost(t), "parameter_sensitivity": config_sensitivity(cid),
        "blocks_abstained": abstained, "blocks_traded": blocks_traded,
        "trades_needed_for_significance_at_m": need, "m_tests_assumed": m_tests,
        "observed_trades_per_month": float(len(r) / span_months) if span_months > 0 else None,
    }


def render(d: dict[str, Any]) -> list[str]:
    L = [f"## {d['id']} — status **{d['status']}**", ""]
    passed = [k for k, v in d["checks"].items() if v is True]
    failed = [k for k, v in d["checks"].items() if v is False]
    na = [k for k, v in d["checks"].items() if v is None]
    L += [f"- Gates passed: {', '.join(passed) or 'none'}", f"- Gates failed: **{', '.join(failed) or 'none'}**"]
    if na:
        L.append(f"- Not evaluable: {', '.join(na)}")
    L += [f"- Sample: {d['trades']} OOS trades (gate ≥ 200); lag-1 effective n ≈ {d['effective_n_lag1']:.0f}; "
          f"{d['blocks_abstained']} of 13 walk-forward blocks abstained (no config with ≥ 30 profitable training trades)",
          f"- Expectancy {bp(d['expectancy_r'])} bp of equity/trade, 95% CI [{bp(d['expectancy_ci95'][0])}, "
          f"{bp(d['expectancy_ci95'][1])}] (block bootstrap, 10 000 draws); win rate {pct(d['win_rate'], 1)}, PF "
          f"{d['profit_factor']:.2f}, max DD {pct(d['max_drawdown'], 1)}, net {pct(d['net_return'], 1)}",
          f"- Raw one-sided p: {d['raw_bootstrap_p_10000']:.4f} (10 000 draws; V2 used 2 000: {d['raw_bootstrap_p_2000']}); "
          f"**Holm-adjusted (V2, m = 71): {d['holm_p_v2']:.3f}**; random-entry benchmark p {d['random_p']}; deflated-Sharpe "
          f"probability {(d['dsr'] or {}).get('dsr_prob')}",
          f"- Trades needed for significance at m = {d['m_tests_assumed']} (80% power, observed mean/sd): "
          + (f"≈ {d['trades_needed_for_significance_at_m']:.0f} (at ~{d['observed_trades_per_month']:.1f} trades/month ≈ "
             f"{d['trades_needed_for_significance_at_m'] / max(d['observed_trades_per_month'], 1e-9) / 12:.1f} years of data)"
             if d["trades_needed_for_significance_at_m"] else "n/a (non-positive mean)"), ""]
    L += ["| Breakdown | Trades | Expectancy (bp) |", "|---|---|---|"]
    for k, v in (d["by_pair"] or {}).items():
        L.append(f"| pair {k} | {v['trades']} | {bp(v['expectancy_r'])} |")
    for k, v in (d["by_regime"] or {}).items():
        L.append(f"| regime {k} | {v['trades']} | {bp(v['expectancy_r'])} |")
    for k, v in (d["by_vol"] or {}).items():
        L.append(f"| volatility {k} | {v['trades']} | {bp(v['expectancy_r'])} |")
    L += ["", "Chronological: " + "; ".join(f"{y}: {v['trades']} tr, net {pct(v['net'], 1)}" for y, v in d["by_year"].items()),
          "Six-month blocks: " + "; ".join(f"{b}: {v['trades']} tr {pct(v['net'], 1)}" for b, v in (d["by_block"] or {}).items()), ""]
    c = d["concentration"]
    L += [f"Concentration: top 1 trade = {pct(c['top1_share_of_net'], 0)} of net profit, top 5 = {pct(c['top5_share_of_net'], 0)}, "
          f"top 10 = {pct(c['top10_share_of_net'], 0)}, top 5% ({c['top5pct_trades']} trades) = {pct(c['top5pct_share_of_net'], 0)}. "
          f"Expectancy without top 5 trades {bp(c['expectancy_without_top5'])} bp (PF {c['pf_without_top5'] and round(c['pf_without_top5'], 2)}); "
          f"without top 5% {bp(c['expectancy_without_top5pct'])} bp.", ""]
    L += ["Cost sensitivity (all-in cost per side × multiplier of 0.15%):", "", "| Cost × | Expectancy (bp) | PF | Net |", "|---|---|---|---|"]
    for k, v in d["cost_sensitivity"].items():
        L.append(f"| {k} | {bp(v['expectancy_r'])} | {v['pf'] and round(v['pf'], 2)} | {pct(v['net'], 1)} |")
    be = d["breakeven_cost_per_side"]
    L += ["", f"Break-even all-in cost per side: {pct(be, 3) if be is not None else '> 3%'}.", ""]
    if d["parameter_sensitivity"]:
        L += ["Parameter sensitivity (each pre-registered grid point held FIXED over the whole OOS period — in-sample with "
              "respect to selection, shown only to judge smoothness):", "", "| Config | Trades | Expectancy (bp) | PF | Net |",
              "|---|---|---|---|---|"]
        for p in d["parameter_sensitivity"]:
            L.append(f"| `{p['config']}` | {p['trades']} | {bp(p['expectancy_r'])} | {p['pf'] and round(p['pf'], 2)} | {pct(p['net'], 1)} |")
        L.append("")
    return L


def main() -> int:
    out = {c: analyse(c) for c in CANDIDATES}
    (ROOT / "reports" / "research_v3").mkdir(parents=True, exist_ok=True)
    (ROOT / "reports" / "research_v3" / "diagnostics.json").write_text(json.dumps(out, indent=2, default=str))
    L = ["# V3 failure diagnostics — four promising V2 candidates", "",
         "Source: cached V2 walk-forward OOS trades (2019-01 → 2025-06, research simulator, 0.15%/side + 0.05% stop slippage, "
         "0.5% risk sizing). These are **development results, not validated performance**. No new hypothesis tests are run "
         "here; p-values are recomputed with more bootstrap draws only to remove the 1/2001 resolution floor.", ""]
    for c in CANDIDATES:
        L += render(out[c])
    (ROOT / "reports" / "V3_FAILURE_DIAGNOSTICS.md").write_text("\n".join(L) + "\n")
    for c, d in out.items():
        print(c, d["status"], "n", d["trades"], "p10k", round(d["raw_bootstrap_p_10000"], 5), "holm", round(d["holm_p_v2"], 3),
              "ci", [round(x * 1e4, 2) for x in d["expectancy_ci95"]], "need", d["trades_needed_for_significance_at_m"] and round(d["trades_needed_for_significance_at_m"]),
              "top5share", round(d["concentration"]["top5_share_of_net"] or 0, 2), "breakeven", d["breakeven_cost_per_side"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
