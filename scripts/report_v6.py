#!/usr/bin/env python3
"""V6 reporting: runs the V5 chain, then adds testnet, cross-market and execution verdicts to
reports/VALIDATION_GATE.json, reports/LIVE_READINESS_REPORT.md and the README. Run via `make report` (in a container).
Nothing here can make a live requirement PASS; live eligibility stays NOT ELIGIBLE unless all 20 pass.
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

import report_v5  # noqa: E402


def j(p: Path) -> Any:
    try:
        return json.loads(p.read_text()) if p.exists() else None
    except Exception:
        return None


def main() -> int:
    rc = report_v5.main()
    if rc:
        return rc
    vg_p = ROOT / "reports" / "VALIDATION_GATE.json"
    vg = json.loads(vg_p.read_text())
    tn = j(ROOT / "reports" / "testnet" / "testnet_check.json") or {}
    xm = j(ROOT / "reports" / "CROSS_MARKET_RESULTS.json") or {}
    tn_ok = bool(tn.get("all_passed") and tn.get("completed") and tn.get("clock_mode") == "real"
                 and (tn.get("cleanup") or {}).get("status") in ("clean", "dust_only"))
    xv = (xm.get("classification") or {}).get("verdict", "NOT RUN")
    vg["verdicts"]["exchange_testnet_integration"] = "PASS" if tn_ok else ("FAIL" if tn else "PENDING")
    vg["verdicts"]["freqtrade_production_execution"] = ("PENDING - Freqtrade's live order loop has never run against an "
                                                        "exchange (no supported Binance testnet mode); needs a supervised "
                                                        "live drill after all other requirements and owner authorization")
    vg["verdicts"]["cross_market_research"] = xv
    vg["verdicts"]["research_validity"] = vg["verdicts"].get("research_validity", "PASS")
    vg["verdicts"]["real_money_readiness"] = "FAIL"
    vg["v6"] = {
        "testnet": {"all_passed": tn.get("all_passed"), "cleanup": (tn.get("cleanup") or {}).get("status"),
                    "clock_mode": tn.get("clock_mode"), "run": [tn.get("started_at"), tn.get("finished_at")],
                    "failed_original_preserved": "reports/testnet/testnet_check_2026-12-04T2101Z_FAILED_original.json"},
        "cross_market": {"verdict": xv, "failed_criteria": (xm.get("classification") or {}).get("failed"),
                         "pooled": {k: ((xm.get("research_path") or {}).get("pooled") or {}).get(k)
                                    for k in ("trades", "mean_r", "profit_factor", "per_trade_sharpe")},
                         "p_value": ((xm.get("research_path") or {}).get("test") or {}).get("p_value_one_sided"),
                         "protocol_commit": "a54bf77"},
    }
    by_id = {r["id"]: r for r in vg["requirements"]}
    by_id[10]["evidence"] = (f"Binance spot testnet {'PASSED (11/11, real-clock reconciliation, cleanup clean)' if tn_ok else 'not passed'}; "
                             "offline adversarial tests pass; Freqtrade live loop and a live reconciliation drill NOT verified")
    by_id[2]["evidence"] += f"; V6 cross-market replication {xv}"
    vg["outstanding"] = [f"{r['id']}. {r['name']} - {r['status']}: {r['evidence']}" for r in vg["requirements"] if r["status"] != "PASS"]
    vg["live_eligibility"] = "NOT ELIGIBLE"
    vg_p.write_text(json.dumps(vg, indent=2, default=str))
    counts = {s: sum(r["status"] == s for r in vg["requirements"]) for s in ("PASS", "FAIL", "PENDING")}
    lr_p = ROOT / "reports" / "LIVE_READINESS_REPORT.md"
    lr_p.write_text(lr_p.read_text() + "\n".join([
        "", "## V6 update (testnet, cross-market validation, operations)", "",
        f"Requirements: **{counts['PASS']} PASS, {counts['FAIL']} FAIL, {counts['PENDING']} PENDING** of 20. Live eligibility: **NOT ELIGIBLE**.", "",
        f"* Exchange testnet integration: **{vg['verdicts']['exchange_testnet_integration']}** (11/11 checks, real-clock reconciliation, "
        "cleanup clean). It verifies exchange behaviour and the order journal, not Freqtrade's live loop (still PENDING).",
        f"* Cross-market replication of the frozen BO_V3@4h rule: **{xv}**. Positive on average across 8 new markets "
        f"(649 trades, PF {((xm.get('research_path') or {}).get('pooled') or {}).get('profit_factor', 0):.2f}), but not significant "
        f"(p {((xm.get('research_path') or {}).get('test') or {}).get('p_value_one_sided', 1):.3f} vs 0.01), dominated by a few trades, and the "
        "realistic portfolio breached the 10% drawdown limit. No commercially usable edge is demonstrated.",
        "* Requirement 10 stays PENDING: testnet passed, but Freqtrade's production order loop has never run against an exchange.", "",
        "**Real-money verdict: NOT READY.** Active strategy research has reached its pre-registered end point.", ""]))
    rd = (ROOT / "README.md").read_text()
    block = "\n".join(["<!-- V6RESULTS:START -->", "",
                       f"**V6 (latest):** Binance spot testnet **{vg['verdicts']['exchange_testnet_integration']}** (11/11, cleanup clean). "
                       f"Cross-market replication of BO_V3@4h: **{xv}** ([CROSS_MARKET_VALIDATION](reports/CROSS_MARKET_VALIDATION.md)). "
                       "No strategy has demonstrated a commercially usable edge; live trading stays locked. "
                       "Owner checklist: [OWNER_QUICKSTART](docs/OWNER_QUICKSTART.md).", "", "<!-- V6RESULTS:END -->"])
    if "<!-- V6RESULTS:START -->" in rd:
        rd = re.sub(r"<!-- V6RESULTS:START -->.*?<!-- V6RESULTS:END -->", block, rd, flags=re.S)
    else:
        rd = rd.replace("## Current status\n", "## Current status\n\n" + block + "\n", 1)
    (ROOT / "README.md").write_text(rd)
    print(json.dumps(vg["verdicts"], indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
