"""Preregistered research gates.

These thresholds are written down BEFORE results are seen (config/research.json, committed). They
are pass/fail criteria for *continuing to paper trading toward a pilot*, not predictions. Failing,
or having too little data, keeps the system paper-only. Results are never tuned to pass a gate.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

PASS = "PASS"  # noqa: S105 - gate status, not a credential
FAIL = "FAIL"
INCONCLUSIVE = "INCONCLUSIVE"


@dataclass
class GateResult:
    name: str
    status: str
    observed: Any
    threshold: Any
    note: str = ""


@dataclass
class GateReport:
    overall: str
    results: list[GateResult] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"overall": self.overall, "results": [asdict(r) for r in self.results], "notes": self.notes}


def evaluate_gates(oos: dict[str, Any], gates: dict[str, Any]) -> GateReport:
    """``oos``: aggregated out-of-sample metrics (development walk-forward + holdout).

    Expected keys: trades, expectancy_ratio, expectancy_ci_lo, profit_factor, max_drawdown,
    stress_expectancy_ratio, regime_expectancy (dict), lookahead_findings (int or None),
    critical_test_failures (int), holdout_contaminated (bool).
    """
    results: list[GateResult] = []
    trades = oos.get("trades") or 0
    min_trades = gates["min_oos_trades"]

    def add(name: str, ok: bool | None, observed: Any, threshold: Any, note: str = "") -> None:
        status = INCONCLUSIVE if ok is None else (PASS if ok else FAIL)
        results.append(GateResult(name, status, observed, threshold, note))

    enough = trades >= min_trades
    # Too few trades is not evidence either way -> INCONCLUSIVE (never PASS).
    add("sample_size", True if enough else None, trades, f">= {min_trades} closed OOS trades",
        "" if enough else "insufficient sample: results cannot establish an edge")

    exp = oos.get("expectancy_ratio")
    hi = oos.get("expectancy_ci_hi")
    if exp is None:
        exp_ok: bool | None = None
    elif enough:
        exp_ok = exp > 0
    else:
        # Small sample: only a statistically clear LOSS is decisive (whole 95% CI below zero).
        exp_ok = False if (hi is not None and hi < 0) else None
    add("positive_net_expectancy", exp_ok, exp, "> 0 (net of costs)",
        f"95% CI upper bound {hi:.5f}" if hi is not None else "")

    lo = oos.get("expectancy_ci_lo")
    add("expectancy_ci_excludes_zero", None if lo is None or not enough else lo > 0, lo,
        "95% block-bootstrap lower bound > 0", "informational strictness; see README")

    pf = oos.get("profit_factor")
    add("profit_factor", None if pf is None or not enough else pf >= gates["min_profit_factor"], pf,
        f">= {gates['min_profit_factor']}")

    dd = oos.get("max_drawdown")
    add("max_drawdown", None if dd is None else dd <= gates["max_drawdown"], dd, f"<= {gates['max_drawdown']}")

    sx = oos.get("stress_expectancy_ratio")
    add("cost_stress", None if sx is None or not enough else sx > 0, sx, "> 0 at stressed costs")

    reg = oos.get("regime_expectancy") or {}
    min_regimes = gates.get("min_regimes_with_trades", 3)
    covered = {k: v for k, v in reg.items() if v.get("trades", 0) >= gates.get("min_trades_per_regime", 10)}
    if len(covered) < min_regimes:
        add("regime_stability", None, {k: v.get("trades") for k, v in reg.items()},
            f">= {min_regimes} regimes with enough trades")
    else:
        bad = [k for k, v in covered.items() if v.get("expectancy_ratio", 0) < gates.get("min_regime_expectancy", -0.002)]
        add("regime_stability", not bad, {k: v.get("expectancy_ratio") for k, v in covered.items()},
            f"no regime expectancy below {gates.get('min_regime_expectancy', -0.002)}",
            f"failing regimes: {bad}" if bad else "")

    la = oos.get("lookahead_findings")
    add("no_lookahead_bias", None if la is None else la == 0, la, "0 biased signals/columns")

    crit = oos.get("critical_test_failures")
    add("tests_pass", None if crit is None else crit == 0, crit, "0 failing critical tests")

    add("holdout_uncontaminated", not oos.get("holdout_contaminated", False),
        oos.get("holdout_contaminated", False), "holdout evaluated with a single config")

    statuses = {r.status for r in results}
    overall = FAIL if FAIL in statuses else (INCONCLUSIVE if INCONCLUSIVE in statuses else PASS)
    rep = GateReport(overall, results)
    rep.notes.append("Gates are preregistered thresholds, not forecasts. PASS does not imply future profit.")
    if overall != PASS:
        rep.notes.append("System remains PAPER-ONLY. Do not tune parameters to pass gates.")
    return rep
