#!/usr/bin/env python3
"""V5 reporting: runs the V4 chain (report_v4 -> report_v3 -> report_v2), then adds the V5 practical-validation review
to reports/VALIDATION_GATE.json and reports/LIVE_READINESS_REPORT.md. Run via `make report` (inside a container).
Nothing here can make a requirement PASS; live eligibility stays NOT ELIGIBLE unless all 20 pass.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

import report_v4  # noqa: E402


def j(p: Path) -> Any:
    try:
        return json.loads(p.read_text()) if p.exists() else None
    except Exception:
        return None


def main() -> int:
    rc = report_v4.main()
    if rc:
        return rc
    vg_p = ROOT / "reports" / "VALIDATION_GATE.json"
    vg = json.loads(vg_p.read_text())
    pr = j(ROOT / "reports" / "research_v5" / "power_review.json") or {}
    seq = (pr.get("sequential") or {}).get("scenarios") or {}
    hist = seq.get("historical edge (mean as 2019-2025)") or {}
    half = seq.get("half the historical edge") or {}
    vg["verdicts"]["practical_validation"] = ("NO forward-only validation shorter than several years is statistically "
                                              "defensible (reports/PRACTICAL_VALIDATION_REVIEW.md)")
    vg["v5"] = {
        "conclusion": "forward evidence alone needs ~6-8 years with the full historical edge, 10-35 years with a realistic "
                      "shrunk edge; a pre-registered cross-market replication (proposal, not executed) is the only fast "
                      "information source and is mainly a falsification test",
        "bo_v3_4h": {"effective_n": (pr.get("basic") or {}).get("effective_n_ar1"),
                     "mean_r_95ci": (pr.get("uncertainty") or {}).get("mean_r_95ci"),
                     "trades_to_zero_expectancy": (pr.get("concentration") or {}).get("top_trades_to_remove_for_zero_expectancy"),
                     "posterior_mean_sr": (pr.get("shrinkage") or {}).get("posterior_mean_sr"),
                     "anytime_valid_median_years_full_edge": hist.get("anytime_valid_median_years"),
                     "fixed_200_power_half_edge": half.get("fixed_200_trades_power")},
        "proposals_awaiting_owner": ["reports/INDEPENDENT_EVIDENCE_PROPOSAL.md",
                                     "prospective-v5.0 anytime-valid monitoring (PRACTICAL_VALIDATION_REVIEW.md section 4)"],
        "execution_safety": "V5 fixes: converging evidence before not_placed; protective sells never auto-cancelled; journal "
                            "lock; install guard; production path verified offline (reports/ORDER_EXECUTION_SAFETY_REVIEW.md)",
    }
    by_id = {r["id"]: r for r in vg["requirements"]}
    by_id[10]["evidence"] += "; V5 safety review fixed 2 defects (premature not_placed, protective-order cancellation)"
    vg["outstanding"] = [f"{r['id']}. {r['name']} - {r['status']}: {r['evidence']}" for r in vg["requirements"] if r["status"] != "PASS"]
    vg["live_eligibility"] = "NOT ELIGIBLE"
    vg_p.write_text(json.dumps(vg, indent=2, default=str))
    lr_p = ROOT / "reports" / "LIVE_READINESS_REPORT.md"
    counts = {s: sum(r["status"] == s for r in vg["requirements"]) for s in ("PASS", "FAIL", "PENDING")}
    lr_p.write_text(lr_p.read_text() + "\n".join([
        "", "## V5 update (practical validation and final operational review)", "",
        f"Requirements: **{counts['PASS']} PASS, {counts['FAIL']} FAIL, {counts['PENDING']} PENDING** of 20 (unchanged). "
        "Live eligibility: **NOT ELIGIBLE**.", "",
        "* **No statistically defensible forward-only validation shorter than several years exists** "
        f"(BO_V3@4h: median about {hist.get('anytime_valid_median_years', 0):.1f} years even with the full historical edge; "
        f"power at 200 trades only {half.get('fixed_200_trades_power', 0):.0%} if the true edge is half). "
        "See STATISTICAL_POWER_REVIEW.md and PRACTICAL_VALIDATION_REVIEW.md.",
        "* Two proposals await the owner (neither applied): a pre-registered cross-market replication of the frozen rule "
        "(INDEPENDENT_EVIDENCE_PROPOSAL.md) and anytime-valid forward monitoring (prospective-v5.0).",
        "* Order execution: 2 safety defects fixed (premature 'not placed', cancellation of protective orders); the live "
        "journal is verified on Freqtrade's real order path offline (ORDER_EXECUTION_SAFETY_REVIEW.md). Testnet still PENDING.",
        "* Operations: all 5 experiment accounts evaluate every candle; the Mac runs on battery with sleep after ~20 min "
        "idle on power. Owner action required (docs/OWNER_QUICKSTART.md).", "",
        "**Real-money verdict: NOT READY.** No strategy has credible evidence of profitability, and none can obtain it "
        "quickly from forward data. Engineering is not the bottleneck.", ""]))
    print(json.dumps({k: vg["verdicts"][k] for k in ("real_money_readiness", "practical_validation")}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
