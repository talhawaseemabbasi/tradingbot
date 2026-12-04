#!/usr/bin/env python3
"""V4 prospective validation artefacts (no optimisation, no holdout data, no new research).

  estimates    -> reports/research_v4/time_to_evidence.json  (historical trade frequency + per-trade Sharpe of each
                  frozen experiment, from EXISTING development-period outputs only; power-based trade counts)
  equivalence  -> reports/research_v4/equivalence.json      (old vs new code experiment backtests, from reports/runs/v4_equiv)
  registry     -> reports/EXPERIMENT_REGISTRY.json          (frozen configs, hashes, starts, schedule, criteria)
  protocol-md  -> reports/PROSPECTIVE_VALIDATION_PROTOCOL.md (human-readable config/prospective_v4.json)
  all          -> everything above

Host-runnable: PYTHONPATH=backend .venv/bin/python scripts/v4_prospective.py all
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from statistics import NormalDist
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

OUT = ROOT / "reports" / "research_v4"
WF_START, DEV_END = "2019-01-01", "2025-06-01"
SMOKE = ("2024-01-01", "2025-06-01")  # Freqtrade backtest of the exact experiment-account config (development data)
SOURCES = {  # experiment -> (walk-forward OOS trade file, research candidate)
    "EXP_BO1H_v1": ("user_data/research_cache/v2/trades/C_breakout@1h.parquet", "C_breakout@1h"),
    "EXP_BO4H_v1": ("user_data/research_cache/v2/trades/C_breakout@4h.parquet", "C_breakout@4h"),
    "EXP_MOM4H_v1": ("user_data/research_cache/v2/trades/D_momentum@4h.parquet", "D_momentum@4h"),
    "EXP_ADAPT4H_v1": ("user_data/research_cache/v2/trades/ADAPTIVE@4h.parquet", "ADAPTIVE@4h"),
    "EXP_BO4H_V3_v1": ("user_data/research_cache/v3/trades/BO_V3@4h.parquet", "BO_V3@4h"),
}
LOOKS = (30, 60, 120, 200)


def _months(a: str, b: str) -> float:
    return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).days / 30.4375


def equivalence() -> dict[str, Any]:
    src = ROOT / "reports" / "runs" / "v4_equiv" / "summary.json"
    s = json.loads(src.read_text())
    out = {"_comment": "Behaviour-equivalence check of the V4 strategy-code change (live-only order journal). Freqtrade "
                       f"backtests of each experiment-account config, {SMOKE[0]} -> {SMOKE[1]} (development data only, "
                       "before the locked holdout), with the HEAD code (old) and the working-tree code (new). Identical "
                       "trade lists = the change does not alter dry-run/backtest behaviour. In-sample smoke runs - not evidence.",
           "generated_at": datetime.now(UTC).isoformat(timespec="seconds"), "results": s}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "equivalence.json").write_text(json.dumps(out, indent=2) + "\n")
    return out


def estimates() -> dict[str, Any]:
    import numpy as np
    import pandas as pd

    eq = json.loads((OUT / "equivalence.json").read_text())["results"]
    smoke_months = _months(*SMOKE)
    z = NormalDist().inv_cdf(0.99) + NormalDist().inv_cdf(0.80)  # one-sided alpha 0.01, power 80 %
    res: dict[str, Any] = {}
    for eid, (path, cand) in SOURCES.items():
        t = pd.read_parquet(ROOT / path)
        t = t[(t["entry_time"] >= pd.Timestamp(WF_START, tz="UTC")) & (t["exit_time"] < pd.Timestamp(DEV_END, tz="UTC"))]
        r = t["r"].to_numpy(dtype=float)
        sr = float(r.mean() / r.std(ddof=1)) if len(r) > 1 and r.std(ddof=1) > 0 else None
        wf_rate = len(t) / _months(WF_START, DEV_END)
        sm = eq.get(f"{eid}_smoke") or eq.get(eid) or {}
        ft_n = sm.get("trades", sm.get("new_trades"))
        ft_rate = ft_n / smoke_months if ft_n else None
        rates = [x for x in (wf_rate, ft_rate) if x]
        lo, hi = min(rates), max(rates)
        central = ft_rate or wf_rate

        def months_to(n: int, rate: float) -> float:
            return round(n / rate, 1)

        n80 = int(np.ceil((z / sr) ** 2)) if sr and sr > 0 else None
        n80_half = int(np.ceil((z / (sr / 2)) ** 2)) if sr and sr > 0 else None
        res[eid] = {
            "research_candidate": cand,
            "walk_forward_oos": {"period": f"{WF_START} -> {DEV_END}", "trades": int(len(t)), "trades_per_month": round(wf_rate, 2),
                                 "per_trade_sharpe": None if sr is None else round(sr, 3)},
            "freqtrade_exact_config_backtest": {"period": f"{SMOKE[0]} -> {SMOKE[1]}", "trades": ft_n,
                                                "trades_per_month": None if ft_rate is None else round(ft_rate, 2),
                                                "note": "100 USDT account, production risk engine; partly in-sample"},
            "expected_trades_per_month": round(central, 2), "range_trades_per_month": [round(lo, 2), round(hi, 2)],
            "expected_closed_trades_by_day_90": round(central * 90 / 30.4375, 1),
            "months_to_trades": {str(n): {"central": months_to(n, central), "range": [months_to(n, hi), months_to(n, lo)]}
                                 for n in LOOKS},
            "months_to_30_trades": months_to(30, central), "months_to_200_trades": months_to(200, central),
            "trades_for_80pct_power_if_historical_sharpe_holds": n80,
            "trades_for_80pct_power_if_true_sharpe_is_half": n80_half,
            "assumption": ("ESTIMATE, not a result: assumes the future trade frequency resembles the development period "
                           "(both bases shown); market regimes change frequency materially. Power: one-sided alpha 0.01, "
                           "80% power, per-trade Sharpe from walk-forward OOS trades; historical Sharpe is likely "
                           "optimistic after selection, hence the 'half' scenario."),
        }
    out = {"_comment": "Time-to-evidence estimates for the forward experiments (descriptive planning numbers).",
           "generated_at": datetime.now(UTC).isoformat(timespec="seconds"), "experiments": res}
    (OUT / "time_to_evidence.json").write_text(json.dumps(out, indent=2) + "\n")
    return out


def _git(*args: str) -> str:
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=20).stdout.strip()
    except Exception:
        return ""


def registry() -> dict[str, Any]:
    from trademind import experiments as X
    from trademind import prospective as P

    proto = P.load_protocol(ROOT)
    led = X.read_ledger(ROOT)["experiments"]
    est = json.loads((OUT / "time_to_evidence.json").read_text())["experiments"]
    exps = []
    for eid, man in X.manifests(ROOT).items():
        e = led.get(eid)
        start = datetime.fromisoformat(e["started_at"]) if e else None
        reg = json.loads((ROOT / "config" / "experiments" / eid / "registry.json").read_text())
        exps.append({
            "experiment_id": eid, "label": X.LABELS.get(eid, eid), "version": eid.rsplit("_", 1)[-1],
            "evidence_label": "experimental paper", "counts_as_production_validation": False,
            "frozen_strategies": reg["strategies"], "config_hash": man["config_hash"], "file_hashes": man["file_hashes"],
            "frozen_at": man.get("frozen_at"), "virtual_balance_usdt": man.get("virtual_balance_usdt"),
            "execution": ("separate Freqtrade dry-run bot (docker service tradebot-exp-*), simulated fills, 15m execution "
                          "candles, production risk engine with paper limits, own DB/state; no API server, no notifications"),
            "started_at": e["started_at"] if e else None, "start_recorded_in": "reports/research_v3/forward_ledger.json",
            "code_fingerprint_at_start": (e or {}).get("code_fingerprint"), "events": (e or {}).get("events", []),
            "evaluation_schedule": ({"initial_90d": (start + timedelta(days=proto["observation"]["min_days"])).isoformat(),
                                     "futility_looks": [n for n in (30, 60, 120, 200)
                                                        if n < proto["confirmatory_test"]["confirmatory_trades"][eid]],
                                     "confirmatory_test_at_closed_trades": proto["confirmatory_test"]["confirmatory_trades"][eid]}
                                    if start else "starts when the container first runs"),
            "time_to_evidence": est.get(eid),
            "registered_in": {"protocol": "config/prospective_v4.json",
                              "commit": _git("log", "-1", "--format=%h %cI", "--", "config/prospective_v4.json") or "uncommitted"},
        })
    out = {"_comment": "Registry of forward (prospective) experiments. Generated by scripts/v4_prospective.py from the frozen "
                       "configs, manifests and the append-only start ledger. Experimental paper evidence only.",
           "generated_at": datetime.now(UTC).isoformat(timespec="seconds"), "protocol_version": proto["protocol_version"],
           "family_alpha": proto["confirmatory_test"]["alpha_family"],
           "alpha_per_experiment": proto["confirmatory_test"]["alpha_per_experiment"],
           "financial_acceptance": proto["financial_acceptance_at_confirmatory"],
           "confirmatory_trades": proto["confirmatory_test"]["confirmatory_trades"], "experiments": exps}
    (ROOT / "reports" / "EXPERIMENT_REGISTRY.json").write_text(json.dumps(out, indent=2, default=str) + "\n")
    return out


def protocol_md() -> None:
    from trademind import prospective as P

    p = P.load_protocol(ROOT)
    est = json.loads((OUT / "time_to_evidence.json").read_text())["experiments"]
    fa = p["financial_acceptance_at_confirmatory"]
    conf = p["confirmatory_test"]["confirmatory_trades"]
    dm = p["display_minimums"]
    L = ["# Prospective validation protocol (experimental paper accounts)", "",
         f"Machine-readable: `config/prospective_v4.json` (version `{p['protocol_version']}`). It was registered before "
         "EXP_BO4H_V3_v1 started, while every existing experiment account had 0 closed trades. Registry of experiments "
         "with frozen configs, hashes and start times: `reports/EXPERIMENT_REGISTRY.json`.", "",
         "**Evidence label: experimental paper.** Simulated Freqtrade dry-run fills on live market data. These accounts never "
         "count as approved production validation, never promote a strategy and never enable live trading.", "",
         "## 1. What counts as an observation", "",
         f"* {p['observation']['start_rule']}",
         f"* {p['observation']['restart_policy']}",
         f"* {p['observation']['downtime_rule']}",
         "* Total equity = virtual balance + realized + unrealized P&L. Freqtrade holds 1% of the balance back "
         "(`tradable_balance_ratio` 0.99); that reserve is part of equity and is never shown as a loss.", "",
         "## 2. Evaluation schedule", "",
         "| checkpoint | when | what happens | statistics |", "|---|---|---|---|"]
    L += [f"| {c['id']} | {c['when']} | {c['kind']} | {c['statistics']} |" for c in p["checkpoints"]]
    L += ["", "Each checkpoint is evaluated **once** and appended to `reports/research_v4/checkpoint_log.json`. A Telegram alert "
          "is sent when one is reached (if Telegram is configured). The earliest evaluation date (day 90) is **not** an "
          "approval date, and 30 trades is only an initial evidence checkpoint, not proof of profitability.", "",
          "## 3. Statistics: no repeated significance testing", "",
          "* **One confirmatory test per experiment**, performed only when it reaches its pre-registered trade count "
          f"(and >= 90 days): {p['confirmatory_test']['hypothesis']}; {p['confirmatory_test']['statistic']}.",
          "* Confirmatory trade counts: " + ", ".join(f"{k} **{v}**" for k, v in conf.items()) + ". Rule: "
          f"{p['confirmatory_test']['confirmatory_trades_rule']}",
          f"* Family-wise alpha {p['confirmatory_test']['alpha_family']} over the {len(p['experiments_in_family'])} experiments "
          f"(Bonferroni) gives **alpha = {p['confirmatory_test']['alpha_per_experiment']} per experiment**. With a single "
          "efficacy test there is no alpha spending over looks.",
          f"* {p['confirmatory_test']['no_interim_p_values']}",
          f"* Futility looks at 30 / 60 / 120 / 200 trades (those below the confirmatory count) and at day 90: "
          f"{p['futility_rule']['rule']}",
          f"* Display minimums: win rate, profit factor and expectancy need >= {dm['win_rate_min_closed_trades']} closed "
          f"trades; per-trade Sharpe >= {dm['per_trade_sharpe_min_closed_trades']}; daily Sharpe >= {dm['daily_sharpe_min_days']} "
          f"daily observations and >= {dm['daily_sharpe_min_closed_trades']} trades. Below that the dashboard shows "
          "'unavailable' with the reason.", "",
          "## 4. Financial acceptance at the confirmatory checkpoint (all must hold)", "",
          f"* confirmatory one-sided p <= {fa['confirmatory_p_max']}; closed trades >= the experiment's confirmatory count "
          f"(>= 200); >= {fa['min_days']} days",
          f"* profit factor >= {fa['profit_factor_min']}; max drawdown of total equity <= {fa['max_drawdown_total_equity_max']:.0%}",
          "* net P&L still positive after doubling the observed fees",
          f"* each pair net positive if it has >= {fa['both_pairs_net_positive_if_each_has_min_trades']} trades; "
          f">= {fa['calendar_quarters_positive_min_share']:.0%} of calendar quarters positive; no market regime with "
          f">= {fa['no_regime_with_min_trades_negative_mean']} trades has a negative mean",
          f"* uptime >= {fa['uptime_fraction_min']:.0%} and decision coverage >= {fa['decision_coverage_min']:.0%}; config "
          "intact; no unresolved incidents", "",
          f"**What a forward PASS means:** {p['what_a_pass_means']}", "",
          "## 5. How long will this take? (estimates, not results)", "",
          "| experiment | trades/month expected (range) | trades by day 90 | months to 30 trades | months to 200 trades | "
          "confirmatory trades | months to confirmatory test | trades for 80% power (historical Sharpe / half) |",
          "|---|---|---|---|---|---|---|---|"]
    for eid, e in est.items():
        r = e["range_trades_per_month"]
        m30, m200 = e["months_to_trades"]["30"], e["months_to_trades"]["200"]
        nc = conf[eid]
        mc = round(nc / e["expected_trades_per_month"], 1)
        L.append(f"| {eid} | {e['expected_trades_per_month']} ({r[0]}-{r[1]}) | ~{e['expected_closed_trades_by_day_90']:.0f} | "
                 f"{m30['central']} ({m30['range'][0]}-{m30['range'][1]}) | {m200['central']} ({m200['range'][0]}-{m200['range'][1]}) | "
                 f"{nc} | {mc} (~{mc / 12:.1f} years) | "
                 f"{e['trades_for_80pct_power_if_historical_sharpe_holds']} / {e['trades_for_80pct_power_if_true_sharpe_is_half']} |")
    slow = [eid for eid, e in est.items() if e["expected_trades_per_month"] < 3]
    L += ["", "Basis: trade frequency of each frozen config in (a) the development walk-forward 2019-01 -> 2025-06 and "
          "(b) a Freqtrade backtest of the exact 100 USDT account 2024-01 -> 2025-06. Power: one-sided alpha 0.01, 80% power, "
          "per-trade Sharpe of the walk-forward trades; the 'half' column assumes the true edge is half the historical one, "
          "which is plausible after selection from many configurations.", "",
          f"**Plain reading:** {', '.join(slow)} trade about two or three times a month or less (EXP_MOM4H_v1 under once a "
          "month). 90 days will produce only a handful of trades each (about 3-9 for the 4h strategies, ~17 for the 1h "
          "breakout), far too few to say anything about profitability. Every confirmatory test is years away: about 7-8 "
          "years for the two 4h breakouts at their current pace, about 6 years for the 1h breakout, and over a decade for the "
          "momentum and adaptive accounts. If the true edge is half the historical one, even these counts are underpowered. "
          "Statistics cannot substitute for observation time; the honest expectation is that forward evidence alone will not "
          "validate any of these strategies soon.", ""]
    (ROOT / "reports" / "PROSPECTIVE_VALIDATION_PROTOCOL.md").write_text("\n".join(L) + "\n")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["estimates", "equivalence", "registry", "protocol-md", "all"])
    a = ap.parse_args()
    if a.cmd in ("equivalence", "all"):
        equivalence()
    if a.cmd in ("estimates", "all"):
        print(json.dumps({k: {kk: v[kk] for kk in ("expected_trades_per_month", "expected_closed_trades_by_day_90",
                                                     "months_to_30_trades", "months_to_200_trades",
                                                     "trades_for_80pct_power_if_historical_sharpe_holds",
                                                     "trades_for_80pct_power_if_true_sharpe_is_half")}
                          for k, v in estimates()["experiments"].items()}, indent=1))
    if a.cmd in ("registry", "all"):
        registry()
    if a.cmd in ("protocol-md", "all"):
        protocol_md()
    return 0


if __name__ == "__main__":
    sys.exit(main())
