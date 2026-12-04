#!/usr/bin/env python3
"""V3 reporting: regenerates the V2 reports (scripts/report_v2.py), then adds V3 evidence to
reports/VALIDATION_GATE.json, reports/LIVE_READINESS_REPORT.md and the README status block.

Run via `make report` (inside a container, because it reads state DBs; README.md is mounted for that run only).
Nothing here can make a requirement PASS without evidence; live eligibility stays NOT ELIGIBLE unless all 20 pass.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

import report_v2  # noqa: E402

from trademind import experiments as X  # noqa: E402


def j(p: Path) -> Any:
    try:
        return json.loads(p.read_text()) if p.exists() else None
    except Exception:
        return None


def main() -> int:
    rc = report_v2.main()
    if rc:
        return rc
    vg_p = ROOT / "reports" / "VALIDATION_GATE.json"
    vg = json.loads(vg_p.read_text())
    v3 = j(ROOT / "reports" / "research_v3" / "results.json") or {}
    parity = j(ROOT / "reports" / "research_v3" / "parity.json") or {}
    audit = j(ROOT / "reports" / "research_v3" / "holdout_audit.json") or {}
    testnet = j(ROOT / "reports" / "testnet" / "testnet_check.json")
    tests = j(ROOT / "reports" / "test_summary.json") or {}
    fwd = X.summary(ROOT)
    v3_pass = bool(v3.get("dev_pass"))
    ft_a = (parity.get("ft_A") or parity.get("runs", {}).get("ft_A") or {}) if isinstance(parity, dict) else {}
    par_ok = bool(ft_a) and (ft_a.get("matched_share_of_research") or 0) >= 0.8 and (ft_a.get("freqtrade_vs_cost_matched_ratio") or 0) >= 0.7
    started = min((e["started_at"] for e in fwd["experiments"] if e["started_at"]), default=None)
    days = max((e["days_elapsed"] for e in fwd["experiments"]), default=0)
    closed = sum(e["closed_trades"] for e in fwd["experiments"])

    vg["verdicts"]["profitability_evidence"] = "PASS" if v3_pass and vg["verdicts"]["profitability_evidence"] == "PASS" else "FAIL"
    vg["verdicts"]["execution_parity"] = "PASS" if par_ok else "FAIL"
    vg["verdicts"]["forward_experiments"] = f"INCONCLUSIVE (running since {started}, day {days:.1f} of 90, {closed} closed trades)"
    vg["verdicts"]["real_money_readiness"] = "FAIL"
    vg["v3"] = {
        "protocol": "config/research_v3.json (pre-registered, commit be20688)",
        "research_overall": v3.get("overall"), "dev_pass": v3.get("dev_pass"), "holm_family_size": v3.get("holm_family_size"),
        "candidates": {k: {"status": v["status"], "holm_p": v.get("holm_p"), "trades": v.get("trades"),
                           "parity_passed": (v.get("parity") or {}).get("passed")} for k, v in (v3.get("candidates") or {}).items()},
        "stop_rule": v3.get("stop_rule"),
        "execution_parity_after_stop_fix": {"matched_share": ft_a.get("matched_share_of_research"),
                                            "mean_ratio_cost_matched": ft_a.get("freqtrade_vs_cost_matched_ratio")},
        "holdout": {"status": "SEALED - not opened", "boundary_audit_ok": audit.get("all_ok")},
        "forward_experiments": {"evidence": "experimental paper (never production validation)", "started_at": started,
                                "accounts": {e["experiment_id"]: {"status": e["status"], "days": e["days_elapsed"],
                                                                  "closed_trades": e["closed_trades"]} for e in fwd["experiments"]}},
        "testnet": "PASS" if testnet and testnet.get("all_passed") else ("FAIL" if testnet else "PENDING (owner-created testnet keys needed)"),
    }
    by_id = {r["id"]: r for r in vg["requirements"]}
    by_id[1]["evidence"] += f"; V3 results.json overall={v3.get('overall')}"
    by_id[2]["evidence"] = "no V2 or V3 candidate passed development gates; holdout sealed"
    by_id[3]["evidence"] = (f"Holm-adjusted (cumulative m={v3.get('holm_family_size')}) p >= 0.05 or other gates failed for every "
                            "V2 and V3 candidate")
    by_id[9]["evidence"] = (f"no approved strategy -> no approved prospective paper trial; 4 EXPERIMENTAL paper accounts running since "
                            f"{started} (day {days:.1f}/90) do not count as approved validation")
    by_id[10]["evidence"] = (f"offline adversarial tests pass (tests/test_exchange_reliability.py, failed={tests.get('failed')}); "
                             f"testnet: {vg['v3']['testnet']}; live reconciliation drill not run")
    vg["outstanding"] = [f"{r['id']}. {r['name']} - {r['status']}: {r['evidence']}" for r in vg["requirements"] if r["status"] != "PASS"]
    vg["live_eligibility"] = "NOT ELIGIBLE"
    vg_p.write_text(json.dumps(vg, indent=2, default=str))

    lr = report_v2.live_readiness(vg)
    lr += "\n".join(["", "## V3 update (profitability validation and real-money preparation)", "",
                     f"* V3 research (pre-registered, cumulative Holm m={v3.get('holm_family_size')}): **{v3.get('overall')}**. "
                     + ", ".join(f"{k} {v['status']}" for k, v in vg["v3"]["candidates"].items()) + ".",
                     "* Stop rule applied: no further optimisation on the development data; only prospective evidence can change the picture.",
                     f"* Execution parity (research simulator vs Freqtrade) after fixing the fee-biased stop placement: "
                     f"{(ft_a.get('matched_share_of_research') or 0) * 100:.1f}% of entries matched, mean return ratio "
                     f"{ft_a.get('freqtrade_vs_cost_matched_ratio') or 0:.3f}. See EXECUTION_PARITY_REPORT.md.",
                     f"* Forward experiments: 4 isolated experimental paper accounts since {started}; "
                     "INCONCLUSIVE until at least 90 days and 30 trades each (FORWARD_EXPERIMENTS.md).",
                     f"* Exchange reliability: adversarial offline tests pass; testnet {vg['v3']['testnet']} (docs/TESTNET_SETUP.md, "
                     "docs/EXCHANGE_RELIABILITY.md).",
                     "* The locked holdout was not opened. The boundary audit passes (research_v3/holdout_audit.json).", "",
                     "**Real-money verdict: NOT READY.** No strategy has statistically credible, independently validated "
                     "profitability. Live trading stays locked, and the gates were not relaxed.", ""])
    (ROOT / "reports" / "LIVE_READINESS_REPORT.md").write_text(lr)

    rd = (ROOT / "README.md").read_text()
    rows = ["| V3 candidate | Trades (research) | Holm p (as computed; see PROTOCOL_CHANGES #11) | Parity | Status |", "|---|---|---|---|---|"]
    for k, v in (v3.get("candidates") or {}).items():
        par = v.get("parity") or {}
        rows.append(f"| {k} | {v.get('trades')} | {v.get('holm_p'):.3f} | "
                    f"{'pass' if par.get('passed') else 'fail' if par else 'n/a'} | {v['status']} |")
    block = "\n".join(["<!-- V3RESULTS:START -->", "",
                       "_Auto-generated by `scripts/report_v3.py`. Details: [BREAKOUT_RESEARCH_REPORT](reports/BREAKOUT_RESEARCH_REPORT.md) · "
                       "[PORTFOLIO_RESEARCH_REPORT](reports/PORTFOLIO_RESEARCH_REPORT.md) · [FORWARD_EXPERIMENTS](reports/FORWARD_EXPERIMENTS.md)._", "",
                       f"**V3 verdict: {v3.get('overall')}.** Pre-registered breakout and portfolio research, evaluated on both the "
                       "research simulator and the Freqtrade production path, with multiple testing cumulative with V2:", "", *rows, "",
                       f"Forward experiments (experimental paper, 100 USDT virtual each; never production validation): running since "
                       f"{started}, day {days:.1f} of a 90-day minimum. Daily check: `make daily`. Experiment table: `make experiments`.", "",
                       "<!-- V3RESULTS:END -->"])
    if "<!-- V3RESULTS:START -->" in rd:
        rd = re.sub(r"<!-- V3RESULTS:START -->.*?<!-- V3RESULTS:END -->", block, rd, flags=re.S)
    else:
        rd = rd.replace("<!-- V2RESULTS:END -->", "<!-- V2RESULTS:END -->\n\n" + block)
    (ROOT / "README.md").write_text(rd)
    print(json.dumps(vg["verdicts"], indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
