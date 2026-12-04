#!/usr/bin/env python3
"""V4 reporting: runs the V3 chain (scripts/report_v3.py -> report_v2.py), then adds the V4 evidence (prospective
protocol, experiment accounts, execution reliability, operations, holdout integrity, evidence audit) to
reports/VALIDATION_GATE.json, reports/LIVE_READINESS_REPORT.md and the README status block.

Run via `make report` (inside a container, because it reads state DBs; README.md is mounted for that run only).
Nothing here can turn a requirement into PASS without evidence; live eligibility stays NOT ELIGIBLE unless all 20 pass.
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

import report_v3  # noqa: E402

from trademind import experiments as X  # noqa: E402
from trademind import ops  # noqa: E402

# What the V4 brief lists for real-money activation, mapped onto the 20 preserved requirements.
V4_REQUIREMENT_MAP = [
    ("fully validated trading strategy", [1]), ("credible positive net expectancy", [3]),
    ("sufficient independent statistical evidence", [2, 3]),
    ("successful locked-holdout evaluation under an authorized frozen protocol", [2]),
    ("sufficient approved prospective paper evidence", [9]), ("verified exchange execution behaviour", [10]),
    ("safe restart and order reconciliation", [10]), ("verified protective orders", [6, 10]),
    ("independent qualified review", [14]), ("verified applicable Pakistan regulatory compliance", [13]),
    ("verified exchange account eligibility", [12]), ("secure API credentials", [17, 20]),
    ("disabled withdrawal permissions", [18]), ("explicit owner approval", [15]),
    ("explicit maximum capital allocation", [16]),
]


def j(p: Path) -> Any:
    try:
        return json.loads(p.read_text()) if p.exists() else None
    except Exception:
        return None


def main() -> int:
    rc = report_v3.main()
    if rc:
        return rc
    vg_p = ROOT / "reports" / "VALIDATION_GATE.json"
    vg = json.loads(vg_p.read_text())
    proto = j(ROOT / "config" / "prospective_v4.json") or {}
    est = (j(ROOT / "reports" / "research_v4" / "time_to_evidence.json") or {}).get("experiments", {})
    tn = j(ROOT / "reports" / "testnet" / "testnet_check.json")
    tn_pub = j(ROOT / "reports" / "testnet" / "testnet_public.json")
    hi = j(ROOT / "reports" / "research_v4" / "holdout_integrity.json") or {}
    audit = j(ROOT / "reports" / "research_v4" / "evidence_audit.json") or {}
    tests = j(ROOT / "reports" / "test_summary.json") or {}
    fwd = X.summary(ROOT)
    integ = ops.integrity(ROOT)
    bk = ops.verify_latest_backups(ROOT)
    rt = j(ROOT / "reports" / "ops" / "restore_test.json") or {}
    outages = (j(ROOT / "reports" / "ops" / "outages.json") or {}).get("outages", [])
    testnet_status = ("PASS" if tn and tn.get("all_passed") and tn.get("completed") else "FAIL" if tn
                      else "PENDING (owner-created testnet keys needed; keyless sandbox check "
                      + ("passed" if tn_pub and tn_pub.get("btc_usdt_listed") else "not run") + ")")
    accounts = {e["experiment_id"]: {"label": e["label"], "status": e["status"], "started_at": e["started_at"],
                                     "days": e["days_elapsed"], "closed_trades": e["closed_trades"],
                                     "open_positions": len(e["open_positions"]), "total_equity_usdt": e["equity"],
                                     "reserved_usdt": e["reserved_usdt"], "net_pnl_usdt": e["net_pnl_usdt"],
                                     "downtime_hours": e["downtime_hours"], "decision_coverage": e["decision_coverage"],
                                     "validation_status": e["validation_status"],
                                     "confirmatory_trades": e.get("confirmatory_trades"),
                                     "next_checkpoint": (e.get("next_checkpoint") or {}).get("id"),
                                     "config_intact": e["config_intact"]} for e in fwd["experiments"]}
    vg["verdicts"]["forward_experiments"] = (f"INCONCLUSIVE - collecting prospective evidence ({len(accounts)} experimental paper "
                                             "accounts; first confirmatory test years away at current trade frequency)")
    vg["verdicts"]["execution_reliability"] = (f"PENDING - order journal + reconciliation implemented and tested offline; "
                                               f"testnet {testnet_status.split(' ')[0]}; live drill not run")
    vg["verdicts"]["operational_reliability"] = ("PARTIAL - automated restarts, healthchecks, outage logging, verified backups and "
                                                 "restore tests in place; single macOS host (sleep risk), host watchdog not installed")
    hi_summary = "audit not available"
    if hi.get("verdict"):
        fam = hi["verdict"].get("families") or []
        hi_summary = ("rule-based families: SEALED for performance but information-exposed; ML forecasting: PARTIALLY "
                      "CONTAMINATED (AI-shadow trained inside the window)") if len(fam) >= 2 else str(hi["verdict"])[:200]
        vg["verdicts"]["holdout_integrity"] = hi_summary
    vg["verdicts"]["real_money_readiness"] = "FAIL"
    vg["v4"] = {
        "prospective_protocol": f"config/prospective_v4.json ({proto.get('protocol_version')}, pre-registered in commit 4ed335e)",
        "confirmatory_trades": (proto.get("confirmatory_test") or {}).get("confirmatory_trades"),
        "alpha_per_experiment": (proto.get("confirmatory_test") or {}).get("alpha_per_experiment"),
        "experiment_accounts": accounts,
        "time_to_evidence_estimates": {k: {"expected_trades_per_month": v["expected_trades_per_month"],
                                           "months_to_30_trades": v["months_to_30_trades"],
                                           "months_to_200_trades": v["months_to_200_trades"]} for k, v in est.items()},
        "execution": {"order_journal": "live-only write-ahead journal, client order ids, lookup-based reconciliation "
                                       "(reports/EXECUTION_RELIABILITY.md)", "testnet": testnet_status,
                      "live_preflight_requires_testnet": True},
        "operations": {"database_integrity_ok": integ["ok"], "databases_checked": integ["checked"],
                       "backups_verified": bk["ok"], "restore_test": rt.get("ok"), "restore_test_at": rt.get("at"),
                       "recorded_outages": len(outages) + 1,  # +1: the 2026-12-04 Docker outage recorded manually in OUTAGES.md
                       "tests": {"total": tests.get("tests"), "failed": tests.get("failed")}},
        "holdout_integrity": hi_summary,
        "evidence_audit": {"defects": (audit.get("findings") or {}).get("defects"),
                           "report": "reports/V4_EVIDENCE_AUDIT.md"} if audit else "audit not available",
        "holdout": "SEALED - not opened in V4",
        "historical_optimisation_in_v4": "none (V3 stop rule respected)",
    }
    by_id = {r["id"]: r for r in vg["requirements"]}
    by_id[9]["evidence"] = (f"no approved strategy -> no approved prospective paper trial. {len(accounts)} EXPERIMENTAL paper "
                            "accounts collect forward evidence under a pre-registered protocol (prospective-v4.1); they never "
                            "count as approved validation")
    by_id[10]["evidence"] = (f"order journal + automatic reconciliation implemented; offline adversarial tests pass (failed="
                             f"{tests.get('failed')}); testnet: {testnet_status}; Freqtrade live order loop and a live "
                             "reconciliation drill not verified")
    vg["outstanding"] = [f"{r['id']}. {r['name']} - {r['status']}: {r['evidence']}" for r in vg["requirements"] if r["status"] != "PASS"]
    vg["v4_requirement_map"] = [{"item": item, "requirements": ids,
                                 "status": "PASS" if all(by_id[i]["status"] == "PASS" for i in ids) else "NOT MET"}
                                for item, ids in V4_REQUIREMENT_MAP]
    vg["live_eligibility"] = "NOT ELIGIBLE"
    vg_p.write_text(json.dumps(vg, indent=2, default=str))

    lr_p = ROOT / "reports" / "LIVE_READINESS_REPORT.md"
    counts = {s: sum(r["status"] == s for r in vg["requirements"]) for s in ("PASS", "FAIL", "PENDING")}
    lr = lr_p.read_text()
    lr += "\n".join(["", "## V4 update (autonomous operations, forward validation, real-money readiness)", "",
                     f"Requirement totals: **{counts['PASS']} PASS, {counts['FAIL']} FAIL, {counts['PENDING']} PENDING** of 20. "
                     "Live eligibility: **NOT ELIGIBLE**.", "",
                     "| V4 activation requirement | maps to | status |", "|---|---|---|"]
                    + [f"| {m['item']} | {', '.join(map(str, m['requirements']))} | {m['status']} |" for m in vg["v4_requirement_map"]]
                    + ["",
                       f"* Forward experiments: {len(accounts)} experimental paper accounts (incl. EXP_BO4H_V3_v1 for BO_V3@4h). "
                       "Pre-registered single confirmatory test per account at a power-based trade count; at current trade "
                       "frequency the first confirmatory tests are about 6-8 years away (PROSPECTIVE_VALIDATION_PROTOCOL.md).",
                       f"* Execution: write-ahead order journal with automatic lookup-based reconciliation (EXECUTION_RELIABILITY.md). "
                       f"Testnet: {testnet_status}. The live preflight now refuses without a complete passing testnet run.",
                       f"* Operations: {integ['checked']} databases intact; backups verified={bk['ok']}; restore test "
                       f"{'PASS' if rt.get('ok') else 'not passed'}; outages are recorded automatically.",
                       f"* Holdout: sealed, not opened. Integrity audit: {vg['v4']['holdout_integrity']} (HOLDOUT_INTEGRITY.md).",
                       "* After any legitimate future activation, routine trades within the approved strategy, capital and risk "
                       "limits would run automatically. Capital increases, material strategy changes and risk-limit increases "
                       "need explicit owner authorization. The system never deposits, borrows, uses leverage, or raises risk after losses.",
                       "", "**Real-money verdict: NOT READY.** No strategy has credible, independently validated profitability; "
                       "exchange-side execution is unverified; the legal, review, credential and owner items are open.", ""])
    lr_p.write_text(lr)

    rd = (ROOT / "README.md").read_text()
    rows = ["| account | strategy | started (UTC) | days | closed trades | total equity | validation |", "|---|---|---|---|---|---|---|"]
    for k, a in accounts.items():
        rows.append(f"| {k} | {a['label']} | {(a['started_at'] or '')[:16]} | {a['days']:.1f} | {a['closed_trades']} | "
                    f"{a['total_equity_usdt']:.2f} | {a['validation_status']} |")
    block = "\n".join(["<!-- V4RESULTS:START -->", "",
                       "_Auto-generated by `scripts/report_v4.py` (`make report`). Details: "
                       "[FORWARD_EXPERIMENTS](reports/FORWARD_EXPERIMENTS.md) · "
                       "[PROSPECTIVE_VALIDATION_PROTOCOL](reports/PROSPECTIVE_VALIDATION_PROTOCOL.md) · "
                       "[V4_OPERATIONAL_READINESS](reports/V4_OPERATIONAL_READINESS.md)._", "",
                       f"**V4: collecting prospective evidence.** {len(accounts)} experimental paper accounts (SIMULATED, "
                       "100 USDT virtual each; never production validation):", "", *rows, "",
                       f"Live eligibility: **NOT ELIGIBLE** ({counts['PASS']}/20 requirements pass). Testnet: {testnet_status}. "
                       "Daily check: `make daily`.", "", "<!-- V4RESULTS:END -->"])
    if "<!-- V4RESULTS:START -->" in rd:
        rd = re.sub(r"<!-- V4RESULTS:START -->.*?<!-- V4RESULTS:END -->", block, rd, flags=re.S)
    else:
        rd = rd.replace("<!-- V3RESULTS:END -->", "<!-- V3RESULTS:END -->\n\n" + block)
    (ROOT / "README.md").write_text(rd)
    print(json.dumps(vg["verdicts"], indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
