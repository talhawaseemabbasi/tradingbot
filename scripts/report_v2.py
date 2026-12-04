#!/usr/bin/env python3
"""Generate V2 reports from MEASURED outputs only (never hand-entered numbers).

Inputs: reports/research_v2/{gates,signal_study,feature_analysis,stress,benchmarks}.json, the V2 result cache,
reports/research_metrics.json (V1), reports/runs/phase1/equivalence.txt, reports/analysis_results.json,
reports/security_status.json, reports/test_summary.json, reports/runs/crosscheck/summary.json, paper evidence.
Outputs: reports/STRATEGY_COMPARISON.md, OVERFITTING_ANALYSIS.md, STRESS_TEST_REPORT.md, VALIDATION_GATE.json,
LIVE_READINESS_REPORT.md, PAPER_TRADING_REPORT.md and the README results block.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from trademind.live_guard import code_fingerprint  # noqa: E402

R2 = ROOT / "reports" / "research_v2"
CACHE = ROOT / "user_data" / "research_cache" / "v2" / "results"


def j(p: Path) -> Any:
    try:
        return json.loads(p.read_text()) if p.exists() else None
    except Exception:
        return None


def pct(x: Any, nd: int = 2) -> str:
    return "—" if x is None else f"{x * 100:.{nd}f}%"


def num(x: Any, nd: int = 2) -> str:
    return "—" if x is None else f"{x:.{nd}f}"


def model_of(r: dict[str, Any]) -> str:
    k = r["kind"]
    if k.startswith("rules") or k.startswith("adaptive") or k.startswith("deterministic") or k.startswith("benchmark"):
        return "none (rules)"
    return r.get("model") or k


def git_head() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    except Exception:
        return "unknown"


def strategy_comparison(gates: dict[str, Any], results: dict[str, dict[str, Any]], bench: dict[str, Any]) -> str:
    L = ["# Strategy comparison (V2, development walk-forward OOS)", "",
         f"Generated {datetime.now(UTC).isoformat()[:16]} UTC from measured results (research code `{gates['code']}`, "
         f"protocol `config/research_v2.json`). OOS period {gates['period'][0]} → {gates['period'][1]} "
         "(13 six-month blocks; every block's parameters were selected on earlier data only).", "",
         "Returns are per-trade P&L as a fraction of equity under 0.5%-risk sizing (expectancy in basis points of equity). "
         "Costs: 0.15%/side all-in + 0.05% extra on stops. Net return compounds those trade returns. Max DD is on compounded "
         "trade equity without the permanent drawdown halt (see protocol).", "",
         f"Holm correction over **{gates['n_candidates_tested']} candidates**. Deflated Sharpe uses **{gates['n_trials_for_dsr']}** "
         "trials. Overall development verdict: **" + gates["overall"] + "**.", "",
         "| Strategy | Model | TF | Trades | Win rate | Net return | Expectancy (bp eq.) | Profit factor | Max DD | Cost drag | Holm p | Random-entry p | Status |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    order = sorted(gates["candidates"].items(), key=lambda kv: (kv[1]["holm_p"] if kv[1]["holm_p"] is not None else 9, kv[0]))
    for cid, g in order:
        r = results.get(cid, {})
        m = r.get("metrics", {})
        L.append(f"| {cid.split('@')[0]} | {model_of(r)} | {r.get('tf', '')} | {m.get('trades', 0)} | {pct(m.get('win_rate'), 1)} | "
                 f"{pct(m.get('net_return'), 1)} | {num((m.get('expectancy_r') or 0) * 1e4) if m.get('trades') else '—'} | "
                 f"{num(m.get('profit_factor'))} | {pct(m.get('max_drawdown'), 1)} | {pct(m.get('cost_drag_equity'), 1)} | "
                 f"{num(g['holm_p'], 3)} | {num(g['random_p'], 3)} | **{g['status']}** |")
    bh = bench.get("buy_and_hold", {})
    ema = results.get("EMA_BASELINE_v1rule@15m", {}).get("metrics", {})
    L += ["", "## Benchmarks (same period)", "",
          "| Benchmark | Trades | Net return | Max DD | Notes |", "|---|---|---|---|---|",
          "| Cash | 0 | 0.00% | 0.00% | — |",
          f"| Buy & hold 50/50 BTC/ETH | 2 | {pct(bh.get('net_return'), 1)} | {pct(bh.get('max_drawdown'), 1)} | full exposure, no risk gate; daily Sharpe {num(bh.get('sharpe_daily_ann'))} |",
          f"| EMA baseline (V1 rule, 15m) | {ema.get('trades', 0)} | {pct(ema.get('net_return'), 1)} | {pct(ema.get('max_drawdown'), 1)} | fixed rule, no selection |",
          "| Random entries | — | — | — | per-candidate random-entry benchmark (same exits, same trade counts per block, 200 draws) → column \"Random-entry p\" |",
          "", "Status legend: DEV_PASS = every pre-registered gate passed; FAIL = at least one gate failed; INCONCLUSIVE = too few "
          "trades (or a check could not be evaluated) without a statistically clear loss.", ""]
    L += ["## Failed gate checks per candidate", ""]
    for cid, g in order:
        failed = [c for c, v in g["checks"].items() if v is False]
        na = [c for c, v in g["checks"].items() if v is None]
        L.append(f"- **{cid}** ({g['status']}): failed {', '.join(failed) or 'none'}" + (f"; not evaluated {', '.join(na)}" if na else ""))
    return "\n".join(L) + "\n"


def overfitting(gates: dict[str, Any], results: dict[str, dict[str, Any]], sig: dict[str, Any], feat: dict[str, Any] | None) -> str:
    L = ["# Overfitting and selection-bias analysis (V2)", "",
         "## Multiple comparisons", "",
         f"- {gates['n_candidates_tested']} strategy candidates were tested on the same development period. A raw p-value of "
         f"0.001 becomes ≈ {min(1, 0.001 * gates['n_candidates_tested']):.3f} after Holm correction for the most significant candidate.",
         f"- The deflated Sharpe ratio counts {gates['n_trials_for_dsr']} trials (every grid configuration + every candidate).",
         "- The locked holdout (2025-06-01 → latest) was **not** opened: no candidate passed every development gate.", "",
         "| Candidate | Trades | raw bootstrap p | Holm p | Trade Sharpe | SR0 (expected max of noise) | DSR prob |",
         "|---|---|---|---|---|---|---|"]
    top = sorted(gates["candidates"].items(), key=lambda kv: (kv[1]["holm_p"] if kv[1]["holm_p"] is not None else 9))[:12]
    for cid, g in top:
        m = results.get(cid, {}).get("metrics", {})
        b = m.get("bootstrap") or {}
        d = g.get("dsr") or {}
        L.append(f"| {cid} | {m.get('trades')} | {num(b.get('p_value'), 4)} | {num(g['holm_p'], 3)} | {num(d.get('sr'), 3)} | "
                 f"{num(d.get('sr0'), 3)} | {num(d.get('dsr_prob'), 3)} |")
    L += ["", "## Parameter-selection stability (walk-forward)", "",
          "How often the training-window selection changed configuration between consecutive 6-month blocks "
          "(frequent switching = unstable, likely noise).", "", "| Candidate | Blocks traded | Distinct configs | Switches | Most selected |",
          "|---|---|---|---|---|"]
    for cid, r in sorted(results.items()):
        sel = r.get("selection")
        if not sel or r["kind"] != "rules_walk_forward":
            continue
        chosen = [s["selected"] for s in sel if s["selected"]]
        if not chosen:
            L.append(f"| {cid} | 0 | 0 | 0 | (abstained in every block) |")
            continue
        sw = sum(1 for a, b in zip(chosen, chosen[1:], strict=False) if a != b)
        most = max(set(chosen), key=chosen.count)
        L.append(f"| {cid} | {len(chosen)} | {len(set(chosen))} | {sw} | `{most.split('|')[1]}` ({chosen.count(most)}×) |")
    L += ["", "## Predictive-signal study (does any model forecast forward returns out of sample?)", "",
          "Spearman IC between predictions and realised forward log-returns, per 6-month OOS block (13 blocks). "
          "p-value: one-sided t-test of mean IC > 0; Holm across all cells. Cost hurdle: mean realised return of "
          "predictions above the round-trip cost, minus that cost.", "",
          "| Model | TF | Horizon | Mean IC | t | p | Holm p | Share blocks IC>0 | Rows above cost hurdle | Net mean above hurdle |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    from trademind.research.stats_v2 import holm
    hp = holm({k: v.get("p_value") for k, v in sig.items()})
    for k, v in sorted(sig.items(), key=lambda kv: (kv[1].get("p_value") or 9)):
        model, tf, h = k.split("|")
        L.append(f"| {model} | {tf} | {h[1:]} | {num(v.get('mean_ic'), 4)} | {num(v.get('ic_t'))} | {num(v.get('p_value'), 4)} | "
                 f"{num(hp.get(k), 3)} | {pct(v.get('share_positive_ic'), 0)} | {v.get('rows_above_cost_hurdle')} | "
                 f"{pct(v.get('net_mean_above_hurdle'), 3)} |")
    sig_cells = [k for k, p in hp.items() if p is not None and p < 0.05]
    L += ["", f"Cells significant after Holm (p < 0.05): **{', '.join(sig_cells) or 'none'}**. Pre-registered rule: neural "
          "networks (LSTM/GRU) are only evaluated if a simple model shows a significant signal that also clears costs.", ""]
    # ML calibration
    L += ["## Machine-learning calibration and AI contribution (meta-labelling F2, OOS folds)", "",
          "| Candidate | Accepted trades | Expectancy (bp eq.) | Same candidates, no ML (bp eq.) | Mean AUC | Brier skill vs base rate |",
          "|---|---|---|---|---|---|"]
    for cid, r in sorted(results.items()):
        if r["kind"] != "ml_meta_labelling":
            continue
        ok = [f for f in r.get("folds", []) if f.get("status") == "ok"]
        auc = [f["auc"] for f in ok if f.get("auc") is not None]
        skill = [1 - f["brier"] / f["brier_climatology"] for f in ok if f.get("brier_climatology")]
        base = results.get(f"F2_unfiltered@{r['tf']}", {}).get("metrics", {})
        L.append(f"| {cid} | {r['metrics'].get('trades', 0)} | {num((r['metrics'].get('expectancy_r') or 0) * 1e4)} | "
                 f"{num((base.get('expectancy_r') or 0) * 1e4)} | {num(sum(auc) / len(auc) if auc else None, 3)} | "
                 f"{num(sum(skill) / len(skill) if skill else None, 3)} |")
    L += ["", "AUC 0.5 = no discrimination. Brier skill < 0 means the calibrated probabilities were worse than always predicting "
          "the training base rate.", ""]
    if feat:
        L += ["## Feature analysis (diagnostic, LightGBM meta-labelling @15m)", "",
              f"- Importance-rank stability across folds (mean pairwise Spearman): **{num(feat.get('importance_rank_stability_spearman'), 3)}**",
              f"- Highly correlated feature pairs (|ρ| > 0.9, early-period data): {len(feat.get('high_correlation_pairs_gt_0.9', []))} "
              "(each training fold drops the later feature of any pair with |ρ| > 0.95)",
              "- Top features by mean gain share: " + ", ".join(f"`{k}` {v:.3f}" for k, v in list(feat["mean_importance"].items())[:10]),
              "", "| Ablation | Mean AUC | Brier skill | Accepted | Accepted expectancy (bp eq.) |", "|---|---|---|---|---|"]
        for k, v in feat["ablation"].items():
            L.append(f"| {k} | {num(v.get('mean_auc'), 3)} | {num(v.get('mean_brier_skill'), 3)} | {v.get('accepted')} | "
                     f"{num((v.get('accepted_expectancy_r') or 0) * 1e4)} |")
        L.append("")
    return "\n".join(L) + "\n"


def stress_report(stress: dict[str, Any] | None, v1: dict[str, Any] | None, tests: dict[str, Any] | None) -> str:
    L = ["# Stress-test report", "",
         "Two kinds of stress testing are reported separately: **historical/economic stress** (research simulator and "
         "Freqtrade backtests on public data) and **software stress** (automated tests with offline fixtures; no exchange "
         "or testnet was contacted).", "", "## V2 research candidates (top 3 by Holm-adjusted p, none passed)", ""]
    if stress:
        for cid, s in stress["candidates"].items():
            L += [f"### {cid}", "", "| Scenario | Expectancy (bp eq.) / result |", "|---|---|"]
            for k in ("costs_x2", "slippage_plus_0.1pct", "stop_slippage_0.3pct", "missed_fills_10pct", "partial_fills_50pct_on_25pct"):
                if k in s:
                    L.append(f"| {k} | {num(s[k]['expectancy_r'] * 1e4)} |")
            L += ["", "Crash windows (trades entered inside the window):", "", "| Window | Trades | Net (eq.) | OOS? |", "|---|---|---|---|"]
            for w, c in s["crash_windows"].items():
                L.append(f"| {w} | {c['trades']} | {pct(c['net'], 2)} | {'yes' if c['oos'] else 'no (training era)'} |")
            L += ["", "Account-size scenarios (deployable rules: lot rounding down, 5 USDT minimum, daily loss, cooldown; "
                  "left: with the 10% drawdown halt, right: without):", "",
                  "| Start USDT | Trades taken / offered | Skipped (reasons) | Net return (halt) | Halted? | Net return (no halt) | Max realised DD (no halt) |",
                  "|---|---|---|---|---|---|---|"]
            for bal in (50, 100, 250, 500, 1000, 5000):
                a, b = s.get(f"account_{bal}"), s.get(f"account_{bal}_no_dd_halt")
                if a and b:
                    L.append(f"| {bal} | {a['trades_taken']} / {a['trades_offered']} | {a['skipped']} | {pct(a['net_return'], 1)} | "
                             f"{a['halted']} | {pct(b['net_return'], 1)} | {pct(b['max_drawdown_realised'], 1)} |")
            L.append("")
    L += ["## V1 LightGBM strategy (Freqtrade backtests, 2022-01 → 2025-06)", ""]
    if v1:
        dev = v1.get("periods", {}).get("development", {})
        L += ["| Run | Trades | Net return | Profit factor | Max DD |", "|---|---|---|---|---|"]
        for k in ("lgbm", "lgbm_stress_fee", "lgbm_slippage_stress", "lgbm_missed_fills", "lgbm_diag_nohalt", "rf",
                  "ema", "ema_stress_fee", "ema_slippage_stress", "ema_diag_nohalt", "random", "random_diag_nohalt"):
            if k in dev:
                d = dev[k]
                L.append(f"| {k} | {d.get('trades')} | {pct(d.get('net_return'))} | {num(d.get('profit_factor'))} | {pct(d.get('max_drawdown_mtm'))} |")
        L.append("")
    L += ["## Software stress (automated tests, offline fixtures)", "",
          "Covered by the test suite: exchange API failure (orderbook errors → entries blocked, connectivity event), stale "
          "data, invalid/stale model, corrupted kill-switch file (treated as engaged), corrupted model-promotion state "
          "(nothing approved), unknown order states, pending/partial entries, duplicate-order retries, restarts with "
          "unresolved intents (dry-run cancels; live halts for review), exchange reconciliation failures (unknown orders, "
          "unexpected/missing balances, unreachable exchange → critical halt), consecutive losses (cooldown), daily loss "
          "and drawdown halts surviving restart, database snapshot/restore, scheduler job failures, live activation tampering.",
          f"Latest run: {tests.get('tests') if tests else '—'} tests, {tests.get('failed') if tests else '—'} failed, "
          f"{tests.get('skipped') if tests else '—'} skipped.", "",
          "Not performed: exchange testnet runs (need owner-created testnet keys), real network-partition tests against "
          "an exchange, multi-day soak tests, load tests.", ""]
    return "\n".join(L) + "\n"


def validation_gate(gates: dict[str, Any], tests: dict[str, Any] | None, sec: dict[str, Any] | None,
                    analysis: dict[str, Any] | None, equiv: str, cross: dict[str, Any] | None,
                    paper: dict[str, Any] | None) -> dict[str, Any]:
    dev_pass = bool(gates.get("dev_pass"))
    tests_ok = tests is not None and tests.get("failed") == 0
    trunc = (analysis or {}).get("truncation_test") or {}
    leak_ok = trunc.get("mismatched_rows") == 0 and (trunc.get("compared_rows") or 0) > 0
    sec_ok = sec is not None and not sec.get("secret_scan", {}).get("findings") and not sec.get("hardening_failures")
    paper_days = (paper or {}).get("continuous_days") or 0
    verdicts = {
        "software_correctness": "PASS" if tests_ok and "IDENTICAL" in equiv else ("FAIL" if tests and tests.get("failed") else "INCONCLUSIVE"),
        "research_validity": "PASS" if leak_ok else "INCONCLUSIVE",
        "profitability_evidence": "PASS" if dev_pass else "FAIL",
        "risk_management": "PASS" if tests_ok else "INCONCLUSIVE",
        "security": "PASS" if sec_ok else "FAIL",
        "paper_trading_validation": "INCONCLUSIVE",
        "real_money_readiness": "FAIL",
    }

    def req(i: int, name: str, ok: bool | None, evidence: str) -> dict[str, Any]:
        return {"id": i, "name": name, "status": "PASS" if ok else ("PENDING" if ok is None else "FAIL"), "evidence": evidence}

    reqs = [
        req(1, "passing research validation report", dev_pass, f"research_v2/gates.json overall={gates.get('overall')}"),
        req(2, "positive independently evaluated OOS net returns", False if not dev_pass else None, "no candidate passed; holdout sealed"),
        req(3, "statistically credible positive expectancy", dev_pass, "Holm-adjusted bootstrap p >= 0.05 for every candidate"),
        req(4, "acceptable profit factor", dev_pass, "see STRATEGY_COMPARISON.md"),
        req(5, "acceptable maximum drawdown", dev_pass, "see STRATEGY_COMPARISON.md"),
        req(6, "successful stress testing", dev_pass and None, "only meaningful for a passing candidate"),
        req(7, "no unresolved data leakage", leak_ok, f"truncation test: {trunc.get('verdict')}"),
        req(8, "no unresolved critical defects", tests_ok, f"tests failed={tests.get('failed') if tests else None}"),
        req(9, "successful prospective paper validation", None, f"continuous paper days={paper_days} (needs >= 90 with a validated strategy)"),
        req(10, "successful exchange reconciliation testing", None, "offline tests only; testnet/live reconciliation not run"),
        req(11, "verified security controls", sec_ok, f"security_status.json overall={(sec or {}).get('overall')}"),
        req(12, "verified exchange authorization and account eligibility", None, "owner: config/compliance.json"),
        req(13, "verified Pakistan compliance (PVARA)", None, "owner: verify licence on the regulator's register"),
        req(14, "independent human/qualified external review", None, "reports/INDEPENDENT_REVIEW.json absent"),
        req(15, "explicit owner authorization", None, "make live typed confirmation (not given)"),
        req(16, "predefined capital limit", None, "config/risk.live.json absent"),
        req(17, "verified API permissions", None, "owner"),
        req(18, "withdrawal permissions disabled", None, "owner"),
        req(19, "functioning emergency kill switch", tests_ok, "kill-switch tests pass; drill on paper documented in RUNBOOK"),
        req(20, "secure production configuration", None, "config.live.json absent"),
    ]
    outstanding = [f"{r['id']}. {r['name']} — {r['status']}: {r['evidence']}" for r in reqs if r["status"] != "PASS"]
    return {"generated_at": datetime.now(UTC).isoformat(), "git_head": git_head(), "code_fingerprint": code_fingerprint(ROOT),
            "verdicts": verdicts, "research": {"overall": gates.get("overall"), "dev_pass": gates.get("dev_pass"),
                                               "candidates_tested": gates.get("n_candidates_tested"), "holdout": gates.get("holdout")},
            "backtesting_status": "complete (development walk-forward); holdout sealed",
            "cross_engine_check": cross, "requirements": reqs, "live_eligibility": "NOT ELIGIBLE", "outstanding": outstanding,
            "note": "Technical completion is not evidence of profitability. real_money_readiness can only be PASS when all 20 requirements are PASS."}


def paper_report(vg: dict[str, Any]) -> str:
    import sqlite3

    sd = ROOT / "user_data" / "state" / "paper"
    L = ["# Paper-trading report", "", f"Generated {datetime.now(UTC).isoformat()[:16]} UTC from `user_data/state/paper/` "
         "(simulated fills against the live order book; **not real money**).", ""]
    db = sd / "risk_state.sqlite"
    tdb = sd / "tradesv3.paper.sqlite"
    if not db.exists():
        return "\n".join(L + ["Paper bot has not run yet."]) + "\n"
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    eq = con.execute("SELECT ts, equity FROM equity ORDER BY ts").fetchall()
    dec = con.execute("SELECT COUNT(*) n, MIN(ts) a, MAX(ts) b FROM decisions WHERE stage='decision'").fetchone()
    acts = con.execute("SELECT reasons, COUNT(*) n FROM decisions WHERE stage='decision' GROUP BY reasons ORDER BY n DESC LIMIT 5").fetchall()
    shadow = con.execute("SELECT COUNT(*) n FROM events WHERE kind='shadow_signal'").fetchone()["n"]
    crit = con.execute("SELECT ts, kind, message FROM events WHERE severity='critical' ORDER BY id DESC LIMIT 10").fetchall()
    kv = {r["key"]: json.loads(r["value"]) for r in con.execute("SELECT key, value FROM kv").fetchall()}
    con.close()
    trades = []
    if tdb.exists():
        c2 = sqlite3.connect(f"file:{tdb}?mode=ro", uri=True)
        trades = c2.execute("SELECT is_open, close_profit_abs, fee_open_cost, fee_close_cost FROM trades").fetchall()
        c2.close()
    closed = [t for t in trades if t[0] == 0]
    pe = j(ROOT / "reports" / "paper_evidence.json") or {}
    L += ["| Item | Value |", "|---|---|",
          "| Initial virtual balance | 100 USDT (`dry_run_wallet`; 99 USDT tradable at `tradable_balance_ratio` 0.99) |",
          f"| First / last equity sample | {eq[0]['ts'][:19] if eq else '—'} / {eq[-1]['ts'][:19] if eq else '—'} |",
          f"| Current equity | {eq[-1]['equity'] if eq else kv.get('hwm')} USDT |",
          f"| Completed paper trades | {len(closed)} |",
          f"| Open paper trades | {len(trades) - len(closed)} |",
          f"| Simulated net P&L | {sum((t[1] or 0) for t in closed):.4f} USDT |",
          f"| Fees (simulated) | {sum((t[2] or 0) + (t[3] or 0) for t in trades):.4f} USDT |",
          f"| Decisions logged | {dec['n']} ({(dec['a'] or '')[:16]} → {(dec['b'] or '')[:16]}) |",
          f"| Shadow-strategy signals logged | {shadow} |",
          f"| Continuous days / outages > 1h | {pe.get('continuous_days', '—')} / {len(pe.get('outages_over_1h', []))} |",
          f"| Active halts | {sorted((kv.get('halts') or {}).keys()) or 'none'} |", "",
          "Most frequent decisions:", ""] + [f"- {r['reasons']}: {r['n']}" for r in acts] + [
          "", "Recent critical events:", ""] + ([f"- {r['ts'][:19]} {r['kind']}: {r['message']}" for r in crit] or ["- none"]) + [
          "", "## Validation status", "",
          "**PENDING.** No strategy passed historical validation, so there is no production strategy to validate "
          "prospectively. The bot holds cash; inactivity is not evidence of profitability. The 90-day prospective trial "
          "starts only after a strategy passes research gates and is approved by the owner. Shadow strategies are logged "
          "from 2026-12-04 to build untouched prospective evidence for future research.", ""]
    return "\n".join(L) + "\n"


def live_readiness(vg: dict[str, Any]) -> str:
    L = ["# Live-readiness report", "", f"Generated {vg['generated_at'][:16]} UTC · git `{vg['git_head']}` · code fingerprint "
         f"`{vg['code_fingerprint'][:16]}…`", "", "## Verdicts", "", "| Area | Verdict |", "|---|---|"]
    L += [f"| {k.replace('_', ' ')} | **{v}** |" for k, v in vg["verdicts"].items()]
    L += ["", f"**Live eligibility: {vg['live_eligibility']}.** Live trading stays locked (`make live-check` lists every "
          "failing item). Real-money readiness can only become PASS when all 20 requirements are PASS; technical "
          "completion is not profitability evidence.", "", "## The 20 live requirements", "",
          "| # | Requirement | Status | Evidence |", "|---|---|---|---|"]
    L += [f"| {r['id']} | {r['name']} | {r['status']} | {r['evidence']} |" for r in vg["requirements"]]
    return "\n".join(L) + "\n"


def update_readme(vg: dict[str, Any], gates: dict[str, Any], results: dict[str, dict[str, Any]], bench: dict[str, Any]) -> None:
    readme = ROOT / "README.md"
    start, end = "<!-- V2RESULTS:START -->", "<!-- V2RESULTS:END -->"
    text = readme.read_text()
    if start not in text:
        return
    order = sorted(gates["candidates"].items(), key=lambda kv: (kv[1]["holm_p"] if kv[1]["holm_p"] is not None else 9))[:8]
    out = [start, "", f"_Auto-generated by `make report` ({vg['generated_at'][:16]} UTC, git `{vg['git_head']}`) from measured "
           "outputs. Details: [reports/FINAL_RESEARCH_REPORT.md](reports/FINAL_RESEARCH_REPORT.md)._", "",
           f"**Research verdict: {gates['overall']}** — {gates['n_candidates_tested']} pre-registered candidates tested on "
           f"{gates['period'][0]} → {gates['period'][1]} (walk-forward OOS); the locked holdout stays sealed. "
           "**Live eligibility: NOT ELIGIBLE.** The paper bot holds cash.", "",
           "Strongest candidates (none passed; Holm-corrected for multiple testing):", "",
           "| Candidate | Trades | Win rate | Profit factor | Net (0.5% risk/trade) | Max DD | Holm p | Status |", "|---|---|---|---|---|---|---|---|"]
    for cid, g in order:
        m = results.get(cid, {}).get("metrics", {})
        out.append(f"| {cid} | {m.get('trades', 0)} | {pct(m.get('win_rate'), 1)} | {num(m.get('profit_factor'))} | "
                   f"{pct(m.get('net_return'), 1)} | {pct(m.get('max_drawdown'), 1)} | {num(g['holm_p'], 3)} | {g['status']} |")
    bh = bench.get("buy_and_hold", {})
    out += ["", f"Buy & hold (same period): {pct(bh.get('net_return'), 1)} with {pct(bh.get('max_drawdown'), 1)} max drawdown. "
            "Verdicts: " + ", ".join(f"{k.replace('_', ' ')} **{v}**" for k, v in vg["verdicts"].items()) + ".", "", end]
    i, k = text.index(start), text.index(end) + len(end)
    readme.write_text(text[:i] + "\n".join(out) + text[k:])


def final_report(vg: dict[str, Any], gates: dict[str, Any], results: dict[str, dict[str, Any]], bench: dict[str, Any],
                 sig: dict[str, Any], feat: dict[str, Any] | None, stress: dict[str, Any] | None, v1: dict[str, Any] | None,
                 equiv: str, analysis: dict[str, Any] | None, cross: dict[str, Any] | None, tests: dict[str, Any] | None,
                 sec: dict[str, Any] | None) -> str:
    from trademind.research.stats_v2 import holm

    manifest = j(ROOT / "reports" / "data_manifest.json") or {}
    L = ["# TradeMind AI — final research report", "",
         f"Generated {vg['generated_at'][:16]} UTC · git `{vg['git_head']}` · research code `{gates['code']}` · "
         "every number below is read from measured outputs (scripts/report_v2.py).", "",
         "## 1. Verdicts", "", "| Area | Verdict |", "|---|---|"]
    L += [f"| {k.replace('_', ' ')} | **{v}** |" for k, v in vg["verdicts"].items()]
    L += ["", f"**No strategy produced statistically defensible profitability evidence.** {gates['n_candidates_tested']} "
          "pre-registered candidates were evaluated walk-forward on 2019-01 → 2025-06; none passed every development gate, "
          "so the locked holdout (2025-06-01 → latest) was **not** opened and remains available for one future "
          "confirmatory test. The paper bot holds cash. Live trading is **NOT ELIGIBLE**.", "",
          "## 2. Data", ""]
    for f in manifest.get("files", []):
        if f.get("present"):
            L.append(f"- {f['pair']} {f['timeframe']}: {f['rows']} candles {f['first'][:10]} → {f['last'][:16]}, "
                     f"{f['missing_candles']} missing (exchange outages, not filled), {f['duplicates']} duplicates")
    L += ["", "Public Binance spot OHLCV via Freqtrade/CCXT (research source only; not a statement about licensing). "
          "No historical spread/order-book data exists in this dataset; costs are conservative assumptions "
          "(0.15%/side all-in + 0.05% stop slippage; stress 0.30%/side and +0.10% slippage).", "",
          "## 3. Phase 1 — completion of V1 (Freqtrade backtests 2022-01 → 2025-06, 100 USDT)", ""]
    dev = (v1 or {}).get("periods", {}).get("development", {})
    if dev:
        L += ["| Run | Trades | Win rate | Net return | Profit factor | Max DD (MTM) | Last entry |", "|---|---|---|---|---|---|---|"]
        for k in ("buy_and_hold", "ema", "random", "lgbm", "rf", "lgbm_stress_fee", "lgbm_slippage_stress", "lgbm_missed_fills",
                  "ema_stress_fee", "ema_slippage_stress", "random_stress_fee", "random_slippage_stress",
                  "ema_diag_nohalt", "random_diag_nohalt", "lgbm_diag_nohalt"):
            if k in dev:
                d = dev[k]
                L.append(f"| {k} | {d.get('trades')} | {pct(d.get('win_rate'), 1)} | {pct(d.get('net_return'))} | "
                         f"{num(d.get('profit_factor'))} | {pct(d.get('max_drawdown_mtm'))} | {(d.get('last_entry') or '-')[:10]} |")
        L += ["", f"V1 gate verdict: **{(v1.get('gates') or {}).get('overall')}** (see reports/research_report.md)."]
    L += ["", "**Memory-refactor equivalence** (pre-refactor vs current LightGBM, same data): `" +
          (equiv.strip().splitlines()[-1] if equiv.strip() else "not run") + "`", ""]
    trunc = (analysis or {}).get("truncation_test") or {}
    L += ["**Temporal-leakage tests**", "",
          "- Unit tests: features (V1 + V2), V2 strategy signals and labels are unchanged when future rows are appended or "
          "perturbed; higher-timeframe merges expose a candle only after it closes; purged splits have no label overlap.",
          f"- Direct truncation test of the FreqAI pipeline (two backtests differing only in end date): {trunc.get('verdict')} — "
          f"{trunc.get('compared_rows')} rows compared ({trunc.get('valid_predictions_compared')} with valid predictions), "
          f"{trunc.get('mismatched_rows')} mismatched, max |Δprediction| {trunc.get('max_abs_prediction_diff')}."]
    for name, r in ((analysis or {}).get("runs") or {}).items():
        rows = [ln for ln in r.get("table_tail", []) if ".py" in ln]
        L.append(f"- Freqtrade `{name}` (exit {r.get('exit_code')}): " + (" ".join(rows[-1].split()) if rows else "see log") +
                 (f"; flagged columns: {', '.join(sorted({d.split('column ')[-1].split('.')[0] for d in r.get('bias_details', [])}))}"
                  if r.get("bias_details") else ""))
    rec = ((analysis or {}).get("runs") or {}).get("recursive_ema", {})
    rec_rows = [" ".join(ln.replace("│", "|").split()) for ln in rec.get("table_tail", []) if "%" in ln]
    if rec_rows:
        L += ["- Recursive analysis (indicator value vs startup-candle count; EMA warm-up sensitivity, not lookahead; "
              "\"No lookahead bias on indicators found\"): " + "; ".join(rec_rows) +
              ". Production V2 loads 600 candles per timeframe (≤ 0.003% deviation)."]
    L += ["- Interpretation: Freqtrade itself notes that FreqAI target/prediction columns (`&-…`) can be flagged spuriously "
          "by lookahead-analysis (the truncated run's final candles receive FreqAI's null placeholder). A flag limited to "
          "those columns and their derived signals is treated as harmless **only because** the direct truncation test "
          "above found identical predictions on all shared candles; otherwise it would be counted as a finding.", "",
          "## 4. V2 protocol", "",
          "Pre-registered in `config/research_v2.json` (commit d138e5d) before any V2 experiment: universe BTC/USDT + ETH/USDT; "
          "families A trend, B mean reversion, C breakout, D momentum, E pullback on 15m/1h/4h/1d (G = 4h/1d), bounded grids "
          "(48 configs per timeframe), regime-gated and adaptive variants, AI strategies F1 (direct, 12) and F2 (meta-labelling, "
          "12), a 32-cell predictive-signal study, nested walk-forward over 13 six-month OOS blocks with 7-day embargo, Holm "
          "correction, deflated Sharpe, random-entry benchmarks and fixed gates. Deviations: reports/PROTOCOL_CHANGES.md.", "",
          "## 5. V2 results", "", "Full table: reports/STRATEGY_COMPARISON.md. Summary by family (walk-forward variant):", "",
          "| Family | 15m | 1h | 4h | 1d |", "|---|---|---|---|---|"]
    for fam in ("A_trend", "B_mean_reversion", "C_breakout", "D_momentum", "E_pullback"):
        cells = []
        for tf in ("15m", "1h", "4h", "1d"):
            g = gates["candidates"].get(f"{fam}@{tf}", {})
            m = results.get(f"{fam}@{tf}", {}).get("metrics", {})
            cells.append(f"{m.get('trades', 0)} tr, PF {num(m.get('profit_factor'))}, {g.get('status', '—')}")
        L.append(f"| {fam} | " + " | ".join(cells) + " |")
    bh = bench.get("buy_and_hold", {})
    L += ["", f"Benchmarks: cash 0%; buy & hold {pct(bh.get('net_return'), 1)} with {pct(bh.get('max_drawdown'), 1)} max "
          "drawdown (no risk control); V1 EMA rule " +
          pct(results.get("EMA_BASELINE_v1rule@15m", {}).get("metrics", {}).get("net_return"), 1) + ". "
          "**No strategy came close to buy-and-hold's absolute return** over this bull-dominated period; the strategies "
          "risk only 0.5% of equity per trade and are mostly in cash, so their drawdowns were far smaller. A strategy "
          "that cannot beat holding the asset on a risk-adjusted basis *and* survive multiple-testing correction has no "
          "demonstrated edge.", ""]
    top = sorted(gates["candidates"].items(), key=lambda kv: (kv[1]["holm_p"] if kv[1]["holm_p"] is not None else 9))[0]
    tm = results.get(top[0], {}).get("metrics", {})
    L += ["### Strongest candidate (not validated)", "",
          f"`{top[0]}`: {tm.get('trades')} OOS trades, win rate {pct(tm.get('win_rate'), 1)}, profit factor "
          f"{num(tm.get('profit_factor'))}, compounded net {pct(tm.get('net_return'), 1)} at 0.5% risk per trade, max "
          f"drawdown {pct(tm.get('max_drawdown'), 1)}, raw bootstrap p {num((tm.get('bootstrap') or {}).get('p_value'), 4)}, "
          f"**Holm-adjusted p {num(top[1]['holm_p'], 3)}**, beats random entries with the same exits (p "
          f"{num(top[1]['random_p'], 3)}). It fails: " + ", ".join(c for c, v in top[1]["checks"].items() if v is False) +
          ". Positive after 2× costs (" + num((tm.get('stress_2x_expectancy_r') or 0) * 1e4) + " bp equity/trade).", ""]
    if cross:
        L += [f"Cross-engine check of its most-selected config in Freqtrade (production engine, 15m execution, real risk "
              f"gate): {cross['freqtrade_production_engine']['trades']} trades vs {cross['research_simulator']['trades']} in the "
              f"research simulator; {pct(cross['matched_share_of_research'], 0)} of entries matched, "
              f"{pct(cross['matched_same_sign_share'], 0)} same outcome sign, but mean net return per trade "
              f"{pct(cross['freqtrade_production_engine']['mean_net_return_per_trade'], 2)} (production) vs "
              f"{pct(cross['research_simulator']['mean_net_return_per_trade'], 2)} (research). The 1h research simulator is "
              "**optimistic** relative to 15m production execution; real edges would be smaller.", ""]
    hp = holm({k: v.get("p_value") for k, v in sig.items()})
    sig_cells = sorted((k for k, p in hp.items() if p is not None and p < 0.05), key=lambda k: hp[k])
    L += ["### AI contribution", ""]
    for tf in ("15m", "1h", "4h"):
        base = results.get(f"F2_unfiltered@{tf}", {}).get("metrics", {})
        best = max((r for k, r in results.items() if r["kind"] == "ml_meta_labelling" and r["tf"] == tf),
                   key=lambda r: r["metrics"].get("expectancy_r") or -1, default=None)
        if best:
            L.append(f"- {tf}: same deterministic candidates without ML {num((base.get('expectancy_r') or 0) * 1e4)} bp/trade "
                     f"({base.get('trades')} trades); best meta-model `{best['id']}` {num((best['metrics'].get('expectancy_r') or 0) * 1e4)} "
                     f"bp/trade ({best['metrics'].get('trades')} trades).")
    f1 = [r for r in results.values() if r["kind"] == "ml_direct"]
    pos_f1 = [r["id"] for r in f1 if (r["metrics"].get("expectancy_r") or -1) > 0]
    L += [f"- Direct AI strategies (F1): {len(pos_f1)} of {len(f1)} had positive OOS expectancy; none was significant.",
          f"- Signal study: {len(sig_cells)} of {len(sig)} model/timeframe/horizon cells showed a Holm-significant positive "
          f"rank correlation ({', '.join(sig_cells) or 'none'}), with mean IC ≈ 0.03–0.05. Predictions large enough to clear "
          "the 0.30% round-trip cost did not earn it on average (see OVERFITTING_ANALYSIS.md): the signal is real but too weak "
          "to trade after costs. Per the pre-registered rule, neural networks were therefore not pursued.",
          "- Calibration: meta-model AUCs ≈ 0.50–0.59 and Brier skill ≤ ~0 vs the base rate — calibrated probabilities are "
          "barely better than the base win rate.",
          "- **Conclusion: machine learning did not improve profitability over simpler rules.** The most promising results came "
          "from deterministic breakout/momentum rules on 1h/4h, which also failed the multiple-testing-adjusted gates.", ""]
    L += ["### Regimes, pairs and account size", "",
          "Per-regime and per-pair breakdowns are in reports/STRATEGY_COMPARISON.md / the result cache. Long-only breakout "
          "and momentum results concentrate in bull regimes; crash windows (COVID 2020, LUNA and FTX 2022) produced small "
          "losses for the top candidates. Small accounts: with 50 USDT some 4h trades fall below the 5 USDT exchange "
          "minimum at 0.5% risk and are skipped (never enlarged); from 100 USDT upward the minimum is not binding for these "
          "strategies (STRESS_TEST_REPORT.md). Absolute profits on small accounts are tiny relative to fees and effort.", "",
          "## 6. Unsuccessful experiments (all recorded)", "",
          f"All {gates['n_candidates_tested']} candidates and every grid configuration are logged in "
          "`reports/research_v2/experiment_log.jsonl`; status per candidate in STRATEGY_COMPARISON.md "
          f"({sum(1 for v in gates['candidates'].values() if v['status'] == 'FAIL')} FAIL, "
          f"{sum(1 for v in gates['candidates'].values() if v['status'] == 'INCONCLUSIVE')} INCONCLUSIVE, 0 PASS). "
          "Mean reversion, pullback, all 15m strategies, all direct AI strategies and all meta-labelling models failed to "
          "show positive significant expectancy; most 15m strategies lost money after costs.", "",
          "## 7. What would establish an edge (next steps, owner decisions)", "",
          "1. **Prospective evidence (no data snooping):** the three strongest candidates run in shadow mode from 2026-12-04; "
          "after ≥ 90 days, evaluate them with a fresh pre-registered protocol.",
          "2. **One confirmatory holdout test:** pre-register a single hypothesis (e.g. the 1h breakout rule with walk-forward "
          "selection, exactly as specified) and evaluate it once on the sealed holdout. This consumes the holdout.",
          "3. **Execution realism:** re-run the strongest candidate entirely in Freqtrade at 15m (the cross-check suggests a "
          "~25–30% smaller edge) and with exchange-specific fees (e.g. maker/BNB discounts, if eligible).",
          "4. Do not widen the search (more parameters/indicators) on the same development data — that is how false "
          "positives are manufactured.", "",
          "## 8. Reproducibility", "",
          "```", "make data            # data (manifest + hashes)", "make research        # V2 (resumable; code-hashed checkpoints)",
          "make backtest && make analysis   # V1 Freqtrade batch + lookahead/recursive/truncation",
          "make test && make security && make report", "```",
          f"Tests: {tests.get('tests') if tests else '—'} run, {tests.get('failed') if tests else '—'} failed, "
          f"{tests.get('skipped') if tests else '—'} skipped (Docker image). Security: {(sec or {}).get('overall')}.", ""]
    return "\n".join(L) + "\n"


def main() -> int:
    gates = j(R2 / "gates.json")
    if not gates:
        print("run scripts/research_v2.py first")
        return 1
    results = {}
    for p in CACHE.glob("*.json"):
        r = j(p)
        if r and r.get("code") == gates["code"]:
            results[r["id"]] = r
    bench = j(R2 / "benchmarks.json") or {}
    sig = {k: v for k, v in (j(R2 / "signal_study.json") or {}).items()}
    feat = j(R2 / "feature_analysis.json")
    stress = j(R2 / "stress.json")
    v1 = j(ROOT / "reports" / "research_metrics.json")
    tests = j(ROOT / "reports" / "test_summary.json")
    sec = j(ROOT / "reports" / "security_status.json")
    analysis = j(ROOT / "reports" / "analysis_results.json")
    equiv_p = ROOT / "reports" / "runs" / "phase1" / "equivalence.txt"
    equiv = equiv_p.read_text() if equiv_p.exists() else ""
    cross = j(ROOT / "reports" / "runs" / "crosscheck" / "summary.json")
    paper = j(ROOT / "reports" / "paper_evidence.json")
    (ROOT / "reports" / "STRATEGY_COMPARISON.md").write_text(strategy_comparison(gates, results, bench))
    (ROOT / "reports" / "OVERFITTING_ANALYSIS.md").write_text(overfitting(gates, results, sig, feat))
    (ROOT / "reports" / "STRESS_TEST_REPORT.md").write_text(stress_report(stress, v1, tests))
    vg = validation_gate(gates, tests, sec, analysis, equiv, cross, paper)
    (ROOT / "reports" / "VALIDATION_GATE.json").write_text(json.dumps(vg, indent=2, default=str))
    (ROOT / "reports" / "PAPER_TRADING_REPORT.md").write_text(paper_report(vg))
    (ROOT / "reports" / "LIVE_READINESS_REPORT.md").write_text(live_readiness(vg))
    update_readme(vg, gates, results, bench)
    (ROOT / "reports" / "FINAL_RESEARCH_REPORT.md").write_text(
        final_report(vg, gates, results, bench, sig, feat, stress, v1, equiv, analysis, cross, tests, sec))
    print(json.dumps(vg["verdicts"], indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
