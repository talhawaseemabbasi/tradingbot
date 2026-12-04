#!/usr/bin/env python3
"""Research runner: identical-date backtests of model vs baselines, stress tests, holdout, analysis.

  python scripts/research.py run --period development        # walk-forward OOS research period
  python scripts/research.py run --period holdout --confirm-holdout   # locked holdout (logged)
  python scripts/research.py analysis                         # lookahead + recursive analysis
  python scripts/research.py report                           # metrics, regimes, bootstrap, gates

Every FreqAI prediction in a backtest comes from a model trained only on data before that window
(90-day rolling window, weekly walk-forward), so the development period is out-of-sample with
respect to model fitting. The holdout is additionally untouched by any design decision; every
access is logged and a second access with a different configuration marks it contaminated.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from trademind.validation.splits import HoldoutLock, config_hash  # noqa: E402

RUNS = ROOT / "reports" / "runs"
CODE_FILES = [
    "user_data/strategies/TradeMindStrategy.py", "user_data/freqaimodels/TradeMindLGBMRegressor.py",
    "user_data/freqaimodels/TradeMindRFRegressor.py", "backend/trademind/ft/base_strategy.py",
    "backend/trademind/ft/freqai_model.py", "backend/trademind/features.py",
    "backend/trademind/models/promotion.py", "backend/trademind/risk/engine.py",
    "backend/trademind/risk/sizing.py",
]


def code_hash() -> str:
    h = hashlib.sha256()
    for f in CODE_FILES:
        h.update((ROOT / f).read_bytes())
    cfg = json.loads((ROOT / "config.paper.json").read_text())
    h.update(json.dumps({"freqai": cfg["freqai"], "tm": cfg["trademind"]}, sort_keys=True).encode())
    h.update((ROOT / "config" / "risk.example.json").read_bytes())
    return h.hexdigest()[:10]


def run(cmd: list[str], log: Path) -> int:
    log.parent.mkdir(parents=True, exist_ok=True)
    print(f"[{datetime.now(UTC):%H:%M:%S}] $ {' '.join(cmd)}  > {log.relative_to(ROOT)}", flush=True)
    t0 = time.time()
    with log.open("w") as fh:
        rc = subprocess.call(cmd, cwd=ROOT, stdout=fh, stderr=subprocess.STDOUT)
    print(f"    exit={rc} in {time.time() - t0:.0f}s", flush=True)
    return rc


def backtest(name: str, period: str, timerange: str, strategy: str, fee: float, *, freqaimodel: str | None = None,
             identifier: str | None = None, overrides: dict | None = None, ft: str = "freqtrade") -> int:
    out = RUNS / period / name
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("backtest-result-*"):
        old.unlink()
    cfgs = ["--config", "config.paper.json"]
    ov = dict(overrides or {})
    if freqaimodel is None:
        ov.setdefault("freqai", {})["enabled"] = False
    else:
        ov.setdefault("freqai", {})["identifier"] = identifier
    ov_path = out / "override.json"
    ov_path.write_text(json.dumps(ov, indent=2))
    cfgs += ["--config", str(ov_path.relative_to(ROOT))]
    cmd = [ft, "backtesting", *cfgs, "--strategy", strategy, "--timerange", timerange, "--fee", str(fee),
           "--export", "trades", "--export-directory", str(out.relative_to(ROOT)), "--cache", "none",
           "--enable-protections", "--breakdown", "month"]
    if freqaimodel:
        cmd += ["--freqaimodel", freqaimodel]
    rc = run(cmd, out / "backtest.log")
    (out / "run.json").write_text(json.dumps({
        "name": name, "period": period, "timerange": timerange, "strategy": strategy, "fee": fee,
        "freqaimodel": freqaimodel, "identifier": identifier, "overrides": ov, "exit_code": rc,
        "finished_at": datetime.now(UTC).isoformat(), "code_hash": code_hash(),
    }, indent=2))
    return rc


def cmd_run(args: argparse.Namespace) -> int:
    research = json.loads((ROOT / "config" / "research.json").read_text())
    period = args.period
    if period == "holdout":
        if not args.confirm_holdout:
            print("Refusing: the holdout is locked. Re-run with --confirm-holdout once the design is frozen.")
            return 2
        lock = HoldoutLock(ROOT / "reports" / "holdout_access.jsonl")
        entry = lock.record(config_hash(code_hash()), label=args.label or "holdout")
        print(f"holdout access recorded: {entry}")
    span = research[period]
    timerange = f"{span['start']}-{span['end']}"
    c = research["costs"]
    base_fee, stress_fee = c["base_fee_per_side"], c["stress_fee_per_side"]
    ch = code_hash()
    ident = f"bt-{period}-{ch}"
    models = [m for m in args.models.split(",") if m]
    plan: list[tuple] = [
        ("buy_and_hold", "BuyAndHoldStrategy", base_fee, None, None, None),
        ("ema", "EmaBaselineStrategy", base_fee, None, None, None),
        ("random", "RandomBaselineStrategy", base_fee, None, None, None),
    ]
    if "lgbm" in models:
        plan.append(("lgbm", "TradeMindStrategy", base_fee, "TradeMindLGBMRegressor", f"{ident}-lgbm", None))
    if "rf" in models:
        plan.append(("rf", "TradeMindStrategy", base_fee, "TradeMindRFRegressor", f"{ident}-rf", None))
    if not args.skip_stress:
        slip_fee = c.get("slippage_stress_fee_per_side", 0.0025)
        plan += [
            ("ema_stress_fee", "EmaBaselineStrategy", stress_fee, None, None, None),
            ("random_stress_fee", "RandomBaselineStrategy", stress_fee, None, None, None),
            ("ema_slippage_stress", "EmaBaselineStrategy", slip_fee, None, None, None),
            ("random_slippage_stress", "RandomBaselineStrategy", slip_fee, None, None, None),
        ]
        if "lgbm" in models:
            # Same identifier -> FreqAI reuses the identical walk-forward predictions; only costs differ.
            plan += [
                ("lgbm_stress_fee", "TradeMindStrategy", stress_fee, "TradeMindLGBMRegressor", f"{ident}-lgbm", None),
                ("lgbm_slippage_stress", "TradeMindStrategy", slip_fee, "TradeMindLGBMRegressor", f"{ident}-lgbm", None),
                ("lgbm_missed_fills", "TradeMindStrategy", base_fee, "TradeMindLGBMRegressor", f"{ident}-lgbm",
                 {"trademind": {"backtest_missed_fill_rate": research["missed_fill_stress_rate"]}}),
            ]
    if not args.skip_diagnostics:
        # DIAGNOSTIC (not deployable): human-reset halts relaxed so per-trade edge is measured across all
        # regimes on identical dates. Protections and every other risk control stay active.
        diag = {"trademind": {"risk_config": "config/overrides/risk_diagnostic_no_halt.json"}}
        plan += [
            ("ema_diag_nohalt", "EmaBaselineStrategy", base_fee, None, None, diag),
            ("random_diag_nohalt", "RandomBaselineStrategy", base_fee, None, None, diag),
        ]
        if "lgbm" in models:
            plan.append(("lgbm_diag_nohalt", "TradeMindStrategy", base_fee, "TradeMindLGBMRegressor", f"{ident}-lgbm", diag))
    only = set(args.only.split(",")) if args.only else None
    failures = 0
    for name, strat, fee, model, identifier, ov in plan:
        if only and name not in only:
            continue
        rc = backtest(name, period, timerange, strat, fee, freqaimodel=model, identifier=identifier,
                      overrides=ov, ft=args.freqtrade)
        failures += rc != 0
    print(f"done: {len(plan)} runs planned, {failures} failed. Next: python scripts/research.py report")
    return 1 if failures else 0


def parse_lookahead(text: str) -> list[dict]:
    rows = []
    for line in text.splitlines():
        cells = [c.strip() for c in re.split(r"[│|┃]", line) if c.strip()]
        if len(cells) >= 6 and cells[0].endswith(".py") is False and cells[1].lower() in ("true", "false", "yes", "no"):
            rows.append({"strategy_or_file": cells[0], "has_bias": cells[1].lower() in ("true", "yes"),
                         "cells": cells})
    return rows


def truncation_test(ft: str, ch: str) -> dict:
    """Direct causality check of the whole ML pipeline: identical model config, two backtests that differ
    only in their END date (separate processes). Every prediction on shared candles (except the final
    boundary candle of the shorter run) must be identical; a feature/label/model leak would change them."""
    import pandas as pd

    runs = {"full": "20240301-20240501", "short": "20240301-20240420"}
    for name, tr in runs.items():
        backtest(f"trunc_{name}", "analysis", tr, "TradeMindStrategy", 0.0015, freqaimodel="TradeMindLGBMRegressor",
                 identifier=f"bt-trunc-{name}-{ch}", ft=ft)

    def preds(name: str) -> pd.DataFrame:
        files = sorted((ROOT / "user_data" / "models" / f"bt-trunc-{name}-{ch}" / "backtesting_predictions").glob("*.feather"))
        frames = []
        for f in files:
            d = pd.read_feather(f)
            d["pair"] = f.name.split("_")[1]
            frames.append(d)
        return pd.concat(frames).drop_duplicates(["pair", "date"]).set_index(["pair", "date"]).sort_index()

    a, b = preds("full"), preds("short")
    cutoff = pd.Timestamp("2024-04-20", tz="UTC") - pd.Timedelta(minutes=15)
    idx = b.index[b.index.get_level_values("date") < cutoff].intersection(a.index)
    pa, pb = a.loc[idx], b.loc[idx]
    pred_diff = (pa["&-fwd_ret"] - pb["&-fwd_ret"]).abs()
    mism = int(((pred_diff > 1e-12) | (pa["do_predict"] != pb["do_predict"])).sum())
    return {"compared_rows": int(len(idx)), "mismatched_rows": mism, "max_abs_prediction_diff": float(pred_diff.max()),
            "valid_predictions_compared": int((pa["do_predict"] == 1).sum()),
            "verdict": "no lookahead detected" if mism == 0 and len(idx) > 0 else "MISMATCH - investigate"}


def cmd_analysis(args: argparse.Namespace) -> int:
    """Freqtrade lookahead/recursive analysis on ANALYSIS-ONLY wrappers (user_data/strategies_analysis), which
    inherit the production signal code but bypass the stake/confirm gate that otherwise (correctly) blocks the
    forced unlimited-trades setup these tools use. The overrides only make signals frequent enough to test."""
    research = json.loads((ROOT / "config" / "research.json").read_text())
    out = RUNS / "analysis"
    out.mkdir(parents=True, exist_ok=True)
    ch = code_hash()
    results: dict = {"generated_at": datetime.now(UTC).isoformat(), "code_hash": ch, "runs": {}}
    base_fee = str(research["costs"]["base_fee_per_side"])
    diag = "config/overrides/risk_diagnostic_no_halt.json"
    ema_ov = out / "analysis_override_ema.json"
    ema_ov.write_text(json.dumps({"trademind": {"risk_config": diag, "strategy": {"use_trend_filter": False}}}))
    model_ov = out / "analysis_override_model.json"
    model_ov.write_text(json.dumps({
        "trademind": {"risk_config": diag, "strategy": {"use_trend_filter": False, "entry_margin": -0.0028},
                      "model": {"promotion": {"min_ic": -1.0, "max_mae_ratio_vs_naive": 100.0,
                                              "incumbent_ic_tolerance": 10.0, "min_signal_rows_for_proxy": 1000000,
                                              "min_eval_rows": 1}}},
        "freqai": {"identifier": f"bt-analysis-{ch}"}}))
    sp = ["--strategy-path", "user_data/strategies_analysis"]
    ema_cfg = ["--config", "config.paper.json", "--config", "config/overrides/no_freqai.json",
               "--config", str(ema_ov.relative_to(ROOT)), *sp]
    jobs = [
        ("lookahead_ema", [args.freqtrade, "lookahead-analysis", *ema_cfg, "--strategy", "EmaBaselineSignalsOnly",
                           "--timerange", "20240101-20240401", "--fee", base_fee,
                           "--minimum-trade-amount", "10", "--targeted-trade-amount", "20"]),
        ("recursive_ema", [args.freqtrade, "recursive-analysis", *ema_cfg, "--strategy", "EmaBaselineSignalsOnly",
                           "--timerange", "20240101-20240201", "--startup-candle", "300", "600", "1200"]),
        ("lookahead_model", [args.freqtrade, "lookahead-analysis", "--config", "config.paper.json",
                             "--config", str(model_ov.relative_to(ROOT)), *sp, "--strategy", "TradeMindSignalsOnly",
                             "--freqaimodel", "TradeMindLGBMRegressor", "--timerange", "20240301-20240401",
                             "--fee", base_fee, "--minimum-trade-amount", "5", "--targeted-trade-amount", "10"]),
    ]
    for name, cmd in jobs:
        log = out / f"{name}.log"
        rc = run(cmd, log)
        text = log.read_text(errors="replace")
        rows = [ln for ln in text.splitlines() if "│" in ln]
        bias_lines = [ln.split(" - INFO - ")[-1] for ln in text.splitlines() if "found look ahead bias" in ln]
        results["runs"][name] = {"exit_code": rc, "command": " ".join(cmd), "log": str(log.relative_to(ROOT)),
                                 "table_tail": rows[-10:], "bias_details": sorted(set(bias_lines))[:20]}
    results["truncation_test"] = truncation_test(args.freqtrade, ch)
    (ROOT / "reports" / "analysis_results.json").write_text(json.dumps(results, indent=2))
    print(json.dumps(results["truncation_test"], indent=2))
    print("wrote reports/analysis_results.json")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--period", choices=["development", "holdout"], default="development")
    r.add_argument("--models", default="lgbm,rf")
    r.add_argument("--only", default="")
    r.add_argument("--skip-stress", action="store_true")
    r.add_argument("--skip-diagnostics", action="store_true")
    r.add_argument("--confirm-holdout", action="store_true")
    r.add_argument("--label", default="")
    r.add_argument("--freqtrade", default="freqtrade")
    a = sub.add_parser("analysis")
    a.add_argument("--timerange", default="")
    a.add_argument("--freqtrade", default="freqtrade")
    sub.add_parser("report")
    args = ap.parse_args()
    if args.cmd == "run":
        return cmd_run(args)
    if args.cmd == "analysis":
        return cmd_analysis(args)
    from report import main as report_main  # scripts/report.py

    return report_main()


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).parent))
    sys.exit(main())
