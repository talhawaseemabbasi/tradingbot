"""Central decision engine: BUY / SELL / HOLD / SUSPEND with an auditable explanation.

Inputs: approved strategies (config/approved_strategies.json), their causal signals on closed candles,
market regime, open position state and the independent risk engine's global blocks.
* SUSPEND  - any global risk block (kill switch, halt, stale data, unreconciled state, ...).
* SELL     - an open position's own strategy signals exit (stops/targets are handled by protective orders).
* BUY      - an APPROVED strategy has a new entry signal on the last closed candle, its regime is allowed and
             no risk block applies. The risk engine still sizes and must confirm the order; this engine never
             bypasses it.
* HOLD     - everything else (including "no validated strategy exists": the default state).

An approval is honoured only if it references a research gate result that marks that exact strategy id
as passing; otherwise it is ignored (fail closed) and the reason is recorded.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from trademind.research.strategies_v2 import GRIDS, StrategyConfig

ACTIONS = ("BUY", "SELL", "HOLD", "SUSPEND")
PASSING_STATUSES = {"PASS", "DEV_PASS"}


@dataclass(frozen=True)
class StrategySpec:
    id: str
    family: str
    tf: str
    params: dict[str, Any]
    allowed_regimes: tuple[str, ...] = ()
    mode: str = "shadow"  # "paper" (approved, may trade on paper), "experiment" (research account), "shadow" (log only)
    active_from: str | None = None  # optional ISO UTC window: entries only inside [active_from, active_to)
    active_to: str | None = None
    relative_momentum: bool = False  # only enter if this pair's 30-bar return >= the other pair's

    @property
    def config(self) -> StrategyConfig:
        return StrategyConfig(self.family, tuple((k, _tuple(v)) for k, v in self.params.items()))


def _tuple(v: Any) -> Any:
    return tuple(v) if isinstance(v, list) else v


@dataclass
class Decision:
    pair: str
    candle: str
    action: str
    strategy: str | None
    regime: str | None
    reasons: list[str] = field(default_factory=list)
    shadow_signals: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _all_grids() -> dict[str, dict[str, list[Any]]]:
    grids = dict(GRIDS)
    try:
        from trademind.research_v3.strategies_v3 import GRIDS_V3

        grids.update(GRIDS_V3)
    except ImportError:  # pragma: no cover
        pass
    return grids


def frozen_hash(entry: dict[str, Any]) -> str:
    """Hash of everything that defines an experiment's behaviour; any edit changes it (versioned experiments)."""
    core = {k: entry.get(k) for k in ("experiment_id", "version", "family", "tf", "params", "allowed_regimes",
                                      "relative_momentum", "active_from", "active_to")}
    return hashlib.sha256(json.dumps(core, sort_keys=True, default=str).encode()).hexdigest()


def _validate_params(family: str, params: dict[str, Any]) -> list[str]:
    errs = []
    grids = _all_grids()
    if family not in grids:
        return [f"unknown family {family}"]
    g = grids[family]
    if set(params) != set(g):
        errs.append(f"params {sorted(params)} != pre-registered {sorted(g)}")
    for k, v in params.items():
        if k in g and _tuple(v) not in [(_tuple(x)) for x in g[k]]:
            errs.append(f"{k}={v} outside pre-registered grid")
    return errs


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load_registry(path: Path, gates_path: Path, mode_filter: str) -> tuple[list[StrategySpec], list[str]]:
    """Load strategies of a given mode ('paper', 'experiment' or 'shadow'). Returns (valid specs, problems)."""
    problems: list[str] = []
    if not path.exists():
        return [], []
    try:
        raw = json.loads(path.read_text())
    except Exception as exc:
        return [], [f"{path.name} unreadable: {exc}"]
    gates: dict[str, Any] = {}
    gates_sha = None
    if gates_path.exists():
        gates = json.loads(gates_path.read_text())
        gates_sha = sha256_file(gates_path)
    out = []
    for e in raw.get("strategies", []):
        if e.get("mode", "shadow") != mode_filter:
            continue
        sid = str(e.get("id"))
        errs = _validate_params(e.get("family", ""), e.get("params", {}))
        if mode_filter == "paper":
            cand = (gates.get("candidates") or {}).get(e.get("research_candidate", ""), {})
            if cand.get("status") not in PASSING_STATUSES:
                errs.append(f"research candidate {e.get('research_candidate')} status {cand.get('status')} is not passing")
            if e.get("gates_sha256") != gates_sha:
                errs.append("approval references a different gate report (stale approval)")
            if not e.get("approved_by") or not e.get("approved_at"):
                errs.append("missing owner approval (approved_by/approved_at)")
        if mode_filter == "experiment":
            if not e.get("experiment_id") or not e.get("version"):
                errs.append("experiment entries need experiment_id and version")
            if e.get("frozen_hash") != frozen_hash(e):
                errs.append("frozen_hash mismatch: configuration changed after freezing (start a new versioned experiment)")
        if errs:
            problems.append(f"{sid}: " + "; ".join(errs))
            continue
        out.append(StrategySpec(sid, e["family"], e["tf"], e["params"], tuple(e.get("allowed_regimes", [])), mode_filter,
                                e.get("active_from"), e.get("active_to"), bool(e.get("relative_momentum", False))))
    return out, problems


def decide(pair: str, candle: datetime, *, global_blocks: list[str], in_position: bool, position_strategy: str | None,
           approved_signals: dict[str, dict[str, Any]], shadow_signals: dict[str, dict[str, Any]],
           regime: str | None, approved_ids: list[str]) -> Decision:
    """approved_signals / shadow_signals: id -> {"entry": bool, "exit": bool, "allowed_regimes": [...]}"""
    d = Decision(pair, candle.astimezone(UTC).isoformat(), "HOLD", None, regime)
    d.shadow_signals = [sid for sid, s in shadow_signals.items() if s.get("entry")]
    if global_blocks:
        d.action, d.reasons = "SUSPEND", [f"risk:{b}" for b in global_blocks]
        return d
    if in_position:
        s = approved_signals.get(position_strategy or "", {})
        if s.get("exit"):
            d.action, d.strategy, d.reasons = "SELL", position_strategy, ["strategy_exit_signal"]
        else:
            d.reasons = ["position_open:managed_by_protective_exits"]
        return d
    if not approved_ids:
        d.reasons = ["no_validated_strategy:remain_in_cash"]
        return d
    for sid in approved_ids:
        s = approved_signals.get(sid, {})
        if not s.get("entry"):
            continue
        allowed = s.get("allowed_regimes") or []
        if allowed and regime not in allowed:
            d.reasons.append(f"{sid}:regime_{regime}_not_allowed")
            continue
        d.action, d.strategy = "BUY", sid
        d.reasons.append(f"{sid}:new_entry_signal;risk_engine_must_confirm")
        return d
    if not d.reasons:
        d.reasons = ["no_entry_signal"]
    return d
