#!/usr/bin/env python3
"""Build the research report and gate report from actual backtest exports (never fabricated).

Inputs : reports/runs/<period>/<run>/backtest-result-*.zip  (Freqtrade exports)
         user_data/data/<exchange>/*-1h.feather             (for mark-to-market equity)
         reports/analysis_results.json, reports/test_summary.json, reports/holdout_access.jsonl
Outputs: reports/research_report.md, reports/research_metrics.json, reports/gate_report.json
"""

from __future__ import annotations

import json
import sys
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from trademind.live_guard import strategy_fingerprint  # noqa: E402
from trademind.validation import metrics as M  # noqa: E402
from trademind.validation.gates import evaluate_gates  # noqa: E402
from trademind.validation.regimes import label_regimes, regime_of_trades  # noqa: E402
from trademind.validation.splits import HoldoutLock  # noqa: E402

RUNS = ROOT / "reports" / "runs"
ORDER = ["cash", "buy_and_hold", "random", "ema", "lgbm", "rf", "random_stress_fee", "ema_stress_fee",
         "lgbm_stress_fee", "random_slippage_stress", "ema_slippage_stress", "lgbm_slippage_stress", "lgbm_missed_fills", "random_diag_nohalt", "ema_diag_nohalt", "lgbm_diag_nohalt"]


def _rel(p: Path) -> str:
    try:
        return str(p.resolve().relative_to(ROOT))
    except ValueError:
        return str(p)


def load_export(run_dir: Path) -> dict[str, Any] | None:
    zips = sorted(run_dir.glob("backtest-result-*.zip"))
    if not zips:
        return None
    zf = zipfile.ZipFile(zips[-1])
    name = next(n for n in zf.namelist() if n.endswith(".json") and not n.endswith("_config.json"))
    data = json.loads(zf.read(name))
    strat_name, stats = next(iter(data["strategy"].items()))
    trades = pd.DataFrame(stats["trades"])
    if not trades.empty:
        for c in ("open_date", "close_date"):
            trades[c] = pd.to_datetime(trades[c], utc=True)
        trades["fees_abs"] = trades["stake_amount"] * trades["fee_open"] + trades["amount"] * trades["close_rate"] * trades["fee_close"]
    meta = json.loads((run_dir / "run.json").read_text()) if (run_dir / "run.json").exists() else {}
    return {"strategy": strat_name, "stats": stats, "trades": trades, "meta": meta, "export": _rel(zips[-1])}


def load_closes(exchange: str, pairs: list[str]) -> dict[str, pd.Series]:
    out = {}
    for p in pairs:
        f = ROOT / "user_data" / "data" / exchange / f"{p.replace('/', '_')}-1h.feather"
        df = pd.read_feather(f)
        idx = pd.to_datetime(df["date"], utc=True) + pd.Timedelta(hours=1)  # value known at candle close
        out[p] = pd.Series(df["close"].to_numpy(), index=idx).sort_index()
    return out


def summarize(res: dict[str, Any], closes: dict[str, pd.Series], regimes: pd.Series, boot: dict[str, Any]) -> dict[str, Any]:
    stats, trades = res["stats"], res["trades"]
    start = pd.Timestamp(stats["backtest_start"], tz="UTC") if pd.Timestamp(stats["backtest_start"]).tzinfo is None else pd.Timestamp(stats["backtest_start"])
    end = pd.Timestamp(stats["backtest_end"], tz="UTC") if pd.Timestamp(stats["backtest_end"]).tzinfo is None else pd.Timestamp(stats["backtest_end"])
    bal = float(stats["starting_balance"])
    grid = pd.date_range(start.ceil("h"), end.floor("h"), freq="1h", tz="UTC")
    equity = M.mark_to_market_equity(trades, closes, bal, grid) if not trades.empty else pd.Series(bal, index=grid)
    daily = M.daily_returns(equity)
    ts = M.trade_stats(trades)
    days = (end - start).total_seconds() / 86400
    out: dict[str, Any] = {
        "strategy": res["strategy"], "freqaimodel": res["meta"].get("freqaimodel"), "fee_per_side": res["meta"].get("fee"),
        "timerange": res["meta"].get("timerange"), "export": res["export"],
        "start": str(start), "end": str(end), "days": round(days, 1), "starting_balance": bal,
        **ts.to_dict(),
        "net_return": float(equity.iloc[-1] / bal - 1) if len(equity) else 0.0,
        "freqtrade_profit_total": stats.get("profit_total"),
        "max_drawdown_mtm": M.max_drawdown(equity),
        "sharpe_daily_ann": M.sharpe(daily),
        "sortino_daily_ann": M.sortino(daily),
        "exposure": M.exposure_fraction(trades, start, end) if not trades.empty else 0.0,
        "turnover_ann": M.turnover(trades, float(equity.mean()), days) if not trades.empty else 0.0,
        "exit_reasons": trades["exit_reason"].value_counts().to_dict() if not trades.empty else {},
        "rejected_signals": stats.get("rejected_signals"),
        "bootstrap": M.bootstrap_summary(daily, trades["profit_ratio"] if not trades.empty else pd.Series(dtype=float),
                                         boot.get("block_days", 10)),
    }
    if not trades.empty:
        tr = trades.copy()
        tr["regime"] = regime_of_trades(tr, regimes).to_numpy()
        reg = {}
        for name, g in tr.groupby("regime"):
            reg[name] = {"trades": int(len(g)), "expectancy_ratio": float(g["profit_ratio"].mean()),
                         "net_profit": float(g["profit_abs"].sum()), "win_rate": float((g["profit_abs"] > 0).mean())}
        out["regimes"] = reg
        tr["year"] = tr["close_date"].dt.year
        out["by_year"] = {int(y): {"trades": int(len(g)), "net_profit": float(g["profit_abs"].sum())}
                          for y, g in tr.groupby("year")}
    else:
        out["regimes"], out["by_year"] = {}, {}
    out["first_entry"] = str(trades["open_date"].min()) if not trades.empty else None
    out["last_entry"] = str(trades["open_date"].max()) if not trades.empty else None
    out["_equity_daily"] = equity.resample("1D").last().dropna()
    out["_trade_returns"] = trades["profit_ratio"].astype(float) if not trades.empty else pd.Series(dtype=float)
    return out


def fmt(v: Any, pct: bool = False, nd: int = 2) -> str:
    if v is None or (isinstance(v, float) and not np.isfinite(v)):
        return "n/a"
    if pct:
        return f"{v * 100:.{nd}f}%"
    if isinstance(v, float):
        return f"{v:.{nd}f}"
    return str(v)


def lookahead_findings() -> tuple[int | None, list[str]]:
    """Conservative interpretation of reports/analysis_results.json.

    * EMA lookahead-analysis: any `has_bias = Yes` row is a finding.
    * Model lookahead-analysis: Freqtrade itself notes that FreqAI target/prediction columns ("&-...") can be
      flagged spuriously. A model flag limited to those columns and signals derived from them is accepted as that
      caveat ONLY if the direct truncation test (identical predictions on shared candles) also passes.
    * Truncation test mismatch: always a finding. A tool that did not produce a result: INCONCLUSIVE (None).
    """
    p = ROOT / "reports" / "analysis_results.json"
    if not p.exists():
        return None, ["lookahead/recursive analysis not run (make analysis)"]
    res = json.loads(p.read_text())
    notes: list[str] = []
    findings = 0
    complete = True
    derived = {"do_predict", "enter_long", "enter_tag", "exit_long", "exit_tag", "DI_values"}
    trunc = res.get("truncation_test") or {}
    trunc_ok = trunc.get("mismatched_rows") == 0 and (trunc.get("compared_rows") or 0) > 0
    for name, r in res.get("runs", {}).items():
        rows = [ln for ln in r.get("table_tail", []) if ".py" in ln]
        if not name.startswith("lookahead"):
            notes.append(f"{name}: exit {r['exit_code']} - see {r['log']} (startup-candle variance; informational)")
            continue
        if r["exit_code"] != 0 or not rows or "too few" in " ".join(rows):
            complete = False
            notes.append(f"{name}: no usable result (exit {r['exit_code']}); see {r['log']}")
            continue
        # Table rows: │ filename │ strategy │ has_bias │ total_signals │ ...
        biased = any(len(ln.split("│")) > 3 and ln.split("│")[3].strip() == "Yes" for ln in rows)
        cols = {d.split("column ")[-1].split(".")[0] for d in r.get("bias_details", [])}
        if not biased:
            notes.append(f"{name}: no bias flagged")
        elif name == "lookahead_model" and cols and all(c.startswith("&") or c in derived for c in cols) and trunc_ok:
            notes.append(f"{name}: flagged only FreqAI target/prediction columns and derived signals {sorted(cols)}; "
                         "explained by Freqtrade's documented FreqAI caveat because the direct truncation test passed")
        else:
            findings += 1
            notes.append(f"{name}: BIAS FLAGGED in {sorted(cols) or 'unknown columns'}")
    if trunc:
        notes.append(f"truncation test: {trunc.get('verdict')} ({trunc.get('compared_rows')} rows compared, "
                     f"{trunc.get('valid_predictions_compared')} with valid predictions, "
                     f"{trunc.get('mismatched_rows')} mismatched, max |diff| {trunc.get('max_abs_prediction_diff')})")
        if not trunc_ok:
            findings += 1
    else:
        complete = False
        notes.append("truncation test: not run")
    return (findings if complete else (findings or None)), notes


def governance_section(report: dict[str, Any]) -> list[str]:
    out = ["## Model governance (every weekly candidate, from the model registry)", "",
           "| Period / model | Candidates | Promoted | Rejected | Mean eval IC | Share IC > 0 | Top rejection reasons |",
           "|---|---|---|---|---|---|---|"]
    found = False
    for period in ("development", "holdout"):
        for name in ("lgbm", "rf"):
            run = RUNS / period / name / "run.json"
            if not run.exists():
                continue
            ident = json.loads(run.read_text()).get("identifier")
            f = ROOT / "user_data" / "models" / str(ident) / "trademind_registry.jsonl"
            if not f.exists():
                continue
            recs = [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
            if not recs:
                continue
            found = True
            ics = [r["candidate_metrics"]["ic"] for r in recs if (r.get("candidate_metrics") or {}).get("ic") is not None]
            reasons: dict[str, int] = {}
            for r in recs:
                if r["decision"] == "rejected":
                    for x in r.get("reasons", []):
                        k = x.split(":")[0]
                        reasons[k] = reasons.get(k, 0) + 1
            top = ", ".join(f"{k} ({v})" for k, v in sorted(reasons.items(), key=lambda kv: -kv[1])[:4])
            prom = sum(r["decision"] == "promoted" for r in recs)
            out.append(f"| {period} / {name} | {len(recs)} | {prom} | {len(recs) - prom} | "
                       f"{np.mean(ics):.4f} | {np.mean([i > 0 for i in ics]):.0%} | {top} |")
    if not found:
        out.append("| (no registry found) | | | | | | |")
    out += ["", "IC = Spearman rank correlation between the candidate's predictions and realised labels on its own "
            "purged 7-day evaluation window (never used for fitting). Rejected candidates trade nothing in backtests.", ""]
    return out


def data_section() -> list[str]:
    p = ROOT / "reports" / "data_manifest.json"
    if not p.exists():
        return ["## Data", "", "data manifest missing (run make data)", ""]
    m = json.loads(p.read_text())
    out = ["## Data quality (reports/data_manifest.json)", "", f"Exchange: {m['exchange']} (public OHLCV, research source only). "
           f"All files OK: {m['all_ok']}.", "", "| Pair | TF | Rows | From | To | Missing candles (gaps) | Duplicates |", "|---|---|---|---|---|---|---|"]
    for f in m["files"]:
        if f.get("present"):
            out.append(f"| {f['pair']} | {f['timeframe']} | {f['rows']} | {f['first'][:10]} | {f['last'][:16]} | "
                       f"{f['missing_candles']} ({len(f['gap_ranges'])}) | {f['duplicates']} |")
    out.append("")
    return out


METHOD_NOTES = [
    "## How to read this report", "",
    "- Every model prediction is walk-forward out-of-sample: trained on the previous 90 days only (weekly retrain in backtests).",
    "- Entries execute at the next candle open after a closed-candle signal. Fees 0.15%/side include a spread + slippage allowance.",
    "- `stop_loss` / `trailing_stop_loss` exits are the per-trade ATR stop. Freqtrade labels a stop set above the initial 3% "
    "backstop as 'trailing' even though it is fixed relative to the entry price.",
    "- A run whose *Last entry* is long before the period end stopped trading because a risk halt requiring human review "
    "tripped (e.g. the 10% drawdown halt). That is the risk engine working. `*_diag_nohalt` rows relax only those "
    "human-reset halts to measure per-trade edge across all regimes. They are diagnostics and never a deployable configuration.",
    "- Buy-and-hold bypasses the risk gate (benchmark only), so its drawdown is not comparable to the gated strategies.",
    "- Sharpe/Sortino: daily mark-to-market returns, annualised with sqrt(365), risk-free rate 0. Strategies that are mostly in cash "
    "have small absolute returns, so compare expectancy and profit factor as well.",
    "- Confidence intervals: circular block bootstrap (2000 resamples). Wide intervals mean the data cannot distinguish outcomes.",
    "",
    "## Known limitations", "",
    "- Spread/slippage is a fixed per-side allowance, so fast markets can be worse. The intra-candle order of high/low is "
    "unknown, so conservative rules are used.",
    "- In backtests a rejected weekly candidate trades nothing that week. Live keeps the incumbent for up to 72h, so live "
    "trade frequency can differ.",
    "- Two pairs on one exchange's data. Results may not transfer to other venues, pairs or future regimes.",
    "- Paper trading (simulated fills) and live trading can differ materially from these backtests.",
    "",
]


def update_readme(report: dict[str, Any], gate: Any, la_notes: list[str]) -> None:
    """Write the measured headline results into README.md between the RESULTS markers (never by hand)."""
    readme = ROOT / "README.md"
    if not readme.exists():
        return
    text = readme.read_text()
    start, end = "<!-- RESULTS:START -->", "<!-- RESULTS:END -->"
    if start not in text or end not in text:
        return
    out = [start, "", f"_Auto-generated by `make report` on {report['generated_at'][:16]} UTC from actual backtest exports. "
           "Full detail: [reports/research_report.md](reports/research_report.md)._", "",
           f"**Research gate verdict: {gate.overall}** - the system stays **paper-only**.", ""]
    for period in ("development", "holdout"):
        res = report["periods"].get(period)
        if not res:
            continue
        out += [f"**{period.title()} period** (identical dates, 100 USDT start, 0.15%/side costs):", "",
                "| Run | Trades | Net return | Profit factor | Expectancy/trade | Max DD (MTM) | Last entry |",
                "|---|---|---|---|---|---|---|"]
        for k in sorted(res, key=lambda x: ORDER.index(x) if x in ORDER else 99):
            if k.endswith(("_stress_fee", "_missed_fills", "_slippage_stress")):
                continue
            r = res[k]
            out.append(f"| {k} | {r.get('trades', 0)} | {fmt(r.get('net_return'), True)} | {fmt(r.get('profit_factor'))} | "
                       f"{fmt(r.get('expectancy_ratio'), True, 3)} | {fmt(r.get('max_drawdown_mtm'), True)} | "
                       f"{(r.get('last_entry') or '-')[:10]} |")
        out.append("")
    failing = [f"{r.name} ({r.status})" for r in gate.results if r.status != "PASS"]
    out += [f"Gates not passed: {', '.join(failing) or 'none'}.", "", "Lookahead/causality checks: " + "; ".join(la_notes), "",
            "Interpretation: losses are reported as measured. A FAIL or INCONCLUSIVE gate means there is no evidence of a "
            "tradeable edge after costs. Do not tune parameters to pass the gates, and do not trade real money.", "", end]
    i, j = text.index(start), text.index(end) + len(end)
    readme.write_text(text[:i] + "\n".join(out) + text[j:])


def main() -> int:
    research = json.loads((ROOT / "config" / "research.json").read_text())
    closes = load_closes(research["exchange"], research["pairs"])
    ref = closes[research["regimes"]["reference_pair"]]
    daily_ref = ref.resample("1D").last().dropna()
    regimes = label_regimes(daily_ref, research["regimes"]["lookback_days"], research["regimes"]["trend_threshold"],
                            research["regimes"]["high_vol_threshold"])
    regimes.index = regimes.index.floor("D")

    report: dict[str, Any] = {"generated_at": datetime.now(UTC).isoformat(), "periods": {}}
    trade_returns: dict[str, dict[str, Any]] = {}
    lines = ["# TradeMind AI - Research Report", "",
             f"Generated {report['generated_at']} from actual Freqtrade backtest exports. Nothing here is a forecast.",
             "Profitability is an unproven hypothesis; a backtest - even a good one - does not establish future profit.", ""]
    for period in ("development", "holdout"):
        pdir = RUNS / period
        if not pdir.exists():
            continue
        results = {}
        for run_dir in sorted(p for p in pdir.iterdir() if p.is_dir()):
            res = load_export(run_dir)
            if res is not None:
                results[run_dir.name] = summarize(res, closes, regimes, research["bootstrap"])
        if not results:
            continue
        any_r = next(iter(results.values()))
        results["cash"] = {"strategy": "cash", "trades": 0, "net_return": 0.0, "max_drawdown_mtm": 0.0,
                           "sharpe_daily_ann": None, "sortino_daily_ann": None, "exposure": 0.0, "fees_paid": 0.0,
                           "start": any_r["start"], "end": any_r["end"], "days": any_r["days"]}
        report["periods"][period] = {k: {kk: vv for kk, vv in v.items() if not kk.startswith("_")} for k, v in results.items()}
        trade_returns[period] = {k: v.get("_trade_returns") for k, v in results.items()}
        span = research[period]
        lines += [f"## {period.title()} period ({span['start']} -> {span['end']}, identical dates and starting balance "
                  f"{research['starting_balance']} USDT for every row)", ""]
        lines += ["| Run | Trades | Win% | Avg win | Avg loss | Expectancy/trade | Profit factor | Net return | Max DD (MTM) | Sharpe (daily, ann.) | Sortino | Exposure | Turnover/yr | Fees paid | Last entry |",
                  "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for k in sorted(results, key=lambda x: ORDER.index(x) if x in ORDER else 99):
            r = results[k]
            lines.append(
                f"| {k} | {r.get('trades', 0)} | {fmt(r.get('win_rate'), True, 1)} | {fmt(r.get('avg_win'))} | "
                f"{fmt(r.get('avg_loss'))} | {fmt(r.get('expectancy_ratio'), True, 3)} | {fmt(r.get('profit_factor'))} | "
                f"{fmt(r.get('net_return'), True)} | {fmt(r.get('max_drawdown_mtm'), True)} | {fmt(r.get('sharpe_daily_ann'))} | "
                f"{fmt(r.get('sortino_daily_ann'))} | {fmt(r.get('exposure'), True, 1)} | {fmt(r.get('turnover_ann'), nd=1)} | "
                f"{fmt(r.get('fees_paid'))} | {(r.get('last_entry') or '-')[:10]} |")
        lines += ["", "Fees: base runs use 0.15% per side (0.10% taker + 0.02% half-spread + 0.03% slippage); "
                  "*_stress_fee runs use 0.30% per side. lgbm_missed_fills randomly drops "
                  f"{research['missed_fill_stress_rate']:.0%} of approved entries. Averages are in USDT.", ""]
        lines += ["### Regime breakdown (BTC 30-day trend/volatility at trade entry)", "",
                  "| Run | " + " | ".join(["bull", "bear", "sideways", "high_vol", "unknown"]) + " |", "|---|---|---|---|---|---|"]
        for k in ("random", "ema", "lgbm", "rf", "random_diag_nohalt", "ema_diag_nohalt", "lgbm_diag_nohalt"):
            if k in results:
                reg = results[k].get("regimes", {})
                cells = [f"{reg[g]['trades']} tr, {reg[g]['expectancy_ratio'] * 100:.3f}%" if g in reg else "-"
                         for g in ("bull", "bear", "sideways", "high_vol", "unknown")]
                lines.append(f"| {k} | " + " | ".join(cells) + " |")
        lines += ["", "### Uncertainty (circular block bootstrap, 95% intervals)", "",
                  "| Run | Net return CI | Sharpe CI | Expectancy/trade CI |", "|---|---|---|---|"]
        for k in ("buy_and_hold", "random", "ema", "lgbm", "rf", "random_diag_nohalt", "ema_diag_nohalt", "lgbm_diag_nohalt"):
            if k in results:
                b = results[k].get("bootstrap", {})

                def ci(x: dict | None, pct: bool) -> str:
                    if not x:
                        return "insufficient data"
                    f = (lambda val: f"{val * 100:.2f}%") if pct else (lambda val: f"{val:.2f}")
                    return f"{f(x['point'])} [{f(x['lo'])}, {f(x['hi'])}]"

                lines.append(f"| {k} | {ci(b.get('net_return_ci95'), True)} | {ci(b.get('sharpe_ci95'), False)} | "
                             f"{ci(b.get('expectancy_ratio_ci95'), True)} |")
        lines += ["", "### By calendar year (net profit USDT, trades)", ""]
        for k in ("ema", "lgbm", "rf", "ema_diag_nohalt", "random_diag_nohalt", "lgbm_diag_nohalt"):
            if k in results and results[k].get("by_year"):
                lines.append(f"- {k}: " + ", ".join(f"{y}: {v['net_profit']:.2f} ({v['trades']})" for y, v in results[k]["by_year"].items()))
        lines.append("")

    # ---------------- gates (primary candidate: lgbm)
    dev = report["periods"].get("development", {})
    hold = report["periods"].get("holdout", {})
    cand = [x for x in (dev.get("lgbm"), hold.get("lgbm")) if x]
    la, la_notes = lookahead_findings()
    tests = ROOT / "reports" / "test_summary.json"
    crit = json.loads(tests.read_text()).get("failed") if tests.exists() else None
    gate_payload: dict[str, Any] = {"lookahead_findings": la, "critical_test_failures": crit,
                                    "holdout_contaminated": HoldoutLock(ROOT / "reports" / "holdout_access.jsonl").is_contaminated()}
    if cand:
        n = sum(c["trades"] for c in cand)
        rets = pd.concat([x for x in (trade_returns.get("development", {}).get("lgbm"),
                                      trade_returns.get("holdout", {}).get("lgbm")) if x is not None and len(x)])
        ci_all = M.circular_block_bootstrap(rets.to_numpy(), lambda a: float(a.mean()), 5) if len(rets) else None
        exp = (sum((c["expectancy_ratio"] or 0) * c["trades"] for c in cand) / n) if n else None
        gp = sum(c["gross_profit"] for c in cand)
        gl = sum(c["gross_loss"] for c in cand)
        stress = [x for x in (dev.get("lgbm_stress_fee"), hold.get("lgbm_stress_fee")) if x]
        sn = sum(s["trades"] for s in stress)
        reg: dict[str, dict[str, float]] = {}
        for c in cand:
            for g, v in c.get("regimes", {}).items():
                acc = reg.setdefault(g, {"trades": 0, "sum": 0.0})
                acc["trades"] += v["trades"]
                acc["sum"] += v["expectancy_ratio"] * v["trades"]
        gate_payload.update({
            "trades": n, "expectancy_ratio": exp,
            "expectancy_ci_lo": ci_all[1] if ci_all else None,
            "expectancy_ci_hi": ci_all[2] if ci_all else None,
            "profit_factor": (gp / gl) if gl else None,
            "max_drawdown": max(c["max_drawdown_mtm"] for c in cand),
            "stress_expectancy_ratio": (sum((s["expectancy_ratio"] or 0) * s["trades"] for s in stress) / sn) if sn else None,
            "regime_expectancy": {g: {"trades": v["trades"], "expectancy_ratio": v["sum"] / v["trades"]} for g, v in reg.items() if v["trades"]},
        })
    gate = evaluate_gates(gate_payload, research["gates"])
    if not hold:
        gate.notes.append("Locked holdout has not been evaluated yet; gates use development walk-forward OOS only.")
    cfg = json.loads((ROOT / "config.paper.json").read_text())
    gate_json = {**gate.to_dict(), "generated_at": report["generated_at"], "candidate": "TradeMindStrategy + TradeMindLGBMRegressor",
                 "strategy_fingerprint": strategy_fingerprint(cfg), "inputs": gate_payload, "analysis_notes": la_notes,
                 "periods_included": [p for p in ("development", "holdout") if report["periods"].get(p, {}).get("lgbm")]}
    (ROOT / "reports" / "gate_report.json").write_text(json.dumps(gate_json, indent=2, default=str))
    lines += ["## Preregistered research gates (candidate: LightGBM model)", "",
              f"**Overall: {gate.overall}**", "", "| Gate | Status | Observed | Threshold |", "|---|---|---|---|"]
    for r in gate.results:
        obs = r.observed if not isinstance(r.observed, float) else f"{r.observed:.5f}"
        lines.append(f"| {r.name} | {r.status} | {obs} | {r.threshold} |")
    lines += ["", *[f"- {n}" for n in gate.notes], "", "### Lookahead / recursive analysis", "", *[f"- {n}" for n in la_notes], ""]
    lines += governance_section(report) + data_section() + METHOD_NOTES
    report["gates"] = gate_json
    (ROOT / "reports" / "research_metrics.json").write_text(json.dumps(report, indent=2, default=str))
    (ROOT / "reports" / "research_report.md").write_text("\n".join(lines) + "\n")
    update_readme(report, gate, la_notes)
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
