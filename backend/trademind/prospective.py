"""Prospective (forward) validation protocol - config/prospective_v4.json - applied to the experiment accounts.

* Evaluation schedule and checkpoint detection (append-only checkpoint log, so each look happens exactly once).
* Display rules: statistics below the pre-registered sample sizes are reported as None with a reason.
* Non-binding futility looks (can only argue AGAINST a strategy) and the single confirmatory test at the experiment's
  pre-registered trade count (confirmatory_trades, always >= 200).

Nothing here approves a strategy, edits a registry or touches live trading. Evidence label: "experimental paper".
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from trademind.research.stats_v2 import _cbb_indices

PROTOCOL = Path("config/prospective_v4.json")
CHECKPOINT_LOG = Path("reports/research_v4/checkpoint_log.json")
FUTILITY_LOOKS = (30, 60, 120, 200)
BOOT = {"block": 5, "n_boot": 10000, "seed": 29}


def load_protocol(root: Path) -> dict[str, Any]:
    return json.loads((root / PROTOCOL).read_text())


def gated(value: Any, n: int, min_n: int, what: str = "closed trades") -> tuple[Any, str | None]:
    """Return (value, None) when the sample is large enough, else (None, reason)."""
    if n < min_n:
        return None, f"needs >= {min_n} {what} (has {n})"
    if value is None:
        return None, "undefined for this sample"
    return value, None


def bootstrap_bounds(x: np.ndarray, block: int = BOOT["block"], n_boot: int = BOOT["n_boot"],
                     seed: int = BOOT["seed"]) -> dict[str, Any]:
    """Circular block bootstrap of the mean: one-sided 95% upper bound (futility) and one-sided p for H0: mean <= 0."""
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    n = len(x)
    if n < max(10, 2 * block):
        return {"n": n, "mean": float(x.mean()) if n else None, "upper95": None, "p_value": None}
    rng = np.random.default_rng(seed)
    means = np.empty(n_boot)
    null = np.empty(n_boot)
    xc = x - x.mean()
    for b in range(n_boot):
        idx = _cbb_indices(n, block, rng)
        means[b] = x[idx].mean()
        null[b] = xc[idx].mean()
    m = float(x.mean())
    return {"n": n, "mean": m, "upper95": float(np.percentile(means, 95)),
            "p_value": float((1 + np.sum(null >= m)) / (n_boot + 1))}


def confirmatory_trades(proto: dict[str, Any], eid: str) -> int:
    return int(proto["confirmatory_test"]["confirmatory_trades"].get(eid, 200))


def schedule(started_at: datetime | None, closed_trades: int, now: datetime, proto: dict[str, Any],
             eid: str = "") -> dict[str, Any]:
    """Dated and trade-count checkpoints for one experiment, plus the next one due."""
    if started_at is None:
        return {"checkpoints": [], "next": None}
    n_conf = confirmatory_trades(proto, eid)
    min_days = int(proto["observation"]["min_days"])
    d90 = started_at + timedelta(days=min_days)
    nxt_monday = (now + timedelta(days=(7 - now.weekday()) % 7 or 7)).replace(hour=0, minute=6, second=0, microsecond=0)
    first_next_month = (now.replace(day=1) + timedelta(days=32)).replace(day=1, hour=0, minute=7, second=0, microsecond=0)
    cps: list[dict[str, Any]] = [
        {"id": "weekly_summary", "due": nxt_monday.isoformat(timespec="minutes"), "kind": "descriptive"},
        {"id": "monthly_summary", "due": first_next_month.isoformat(timespec="minutes"), "kind": "descriptive"},
        {"id": "initial_90d", "due": d90.isoformat(timespec="minutes"), "kind": "operational + descriptive review",
         "reached": now >= d90},
    ]
    for n in FUTILITY_LOOKS:
        if n < n_conf:
            cps.append({"id": f"trades_{n}", "due": f"at {n} closed trades ({closed_trades}/{n})",
                        "kind": "futility look (non-binding)", "reached": closed_trades >= n})
    cps.append({"id": "confirmatory", "due": f"at {n_conf} closed trades and >= {min_days} days ({closed_trades}/{n_conf})",
                "kind": "confirmatory evaluation (single test)", "reached": closed_trades >= n_conf and now >= d90})
    pending = [c for c in cps if c["id"] in ("initial_90d", "confirmatory") or c["id"].startswith("trades_")]
    nxt = next((c for c in pending if not c.get("reached")), None)
    return {"checkpoints": cps, "next": nxt}


def read_log(root: Path) -> dict[str, Any]:
    try:
        return json.loads((root / CHECKPOINT_LOG).read_text())
    except Exception:
        return {"_comment": "Append-only log of reached evaluation checkpoints (each look happens once). Never edit by hand.",
                "protocol_version": None, "entries": []}


def _look(kind: str, pnl: np.ndarray, proto: dict[str, Any]) -> dict[str, Any]:
    b = bootstrap_bounds(pnl)
    if kind == "confirmatory":
        alpha = float(proto["confirmatory_test"]["alpha_per_experiment"])
        return {"test": "confirmatory", "n": b["n"], "mean_pnl_usdt": b["mean"], "p_value": b["p_value"], "alpha": alpha,
                "significant": b["p_value"] is not None and b["p_value"] <= alpha}
    return {"test": "futility (non-binding)", "n": b["n"], "mean_pnl_usdt": b["mean"], "upper95": b["upper95"],
            "futility": b["upper95"] is not None and b["upper95"] < 0}


def record_checkpoints(root: Path, experiments: list[dict[str, Any]], now: datetime | None = None) -> list[dict[str, Any]]:
    """Detect checkpoints reached since the last run; evaluate each exactly once; append to the log. Returns new entries."""
    now = now or datetime.now(UTC)
    proto = load_protocol(root)
    log = read_log(root)
    log["protocol_version"] = proto["protocol_version"]
    done = {(e["experiment_id"], e["checkpoint"]) for e in log["entries"]}
    new: list[dict[str, Any]] = []
    for e in experiments:
        eid = e["experiment_id"]
        started = e.get("started_at")
        if not started:
            continue
        start = datetime.fromisoformat(started)
        sch = schedule(start, int(e.get("closed_trades") or 0), now, proto, eid)
        for cp in sch["checkpoints"]:
            if not cp.get("reached") or (eid, cp["id"]) in done:
                continue
            entry: dict[str, Any] = {"experiment_id": eid, "checkpoint": cp["id"], "reached_at": now.isoformat(timespec="seconds"),
                                     "closed_trades": e.get("closed_trades"), "days_elapsed": e.get("days_elapsed")}
            pnl = np.array(e.get("_closed_pnl") or [], dtype=float)
            if cp["id"].startswith("trades_") or cp["id"] == "confirmatory" or (cp["id"] == "initial_90d" and len(pnl) >= 30):
                entry["result"] = _look(cp["id"], pnl, proto)
            else:
                entry["result"] = {"test": "none (descriptive review)", "n": int(len(pnl))}
            log["entries"].append(entry)
            new.append(entry)
    if new:
        p = root / CHECKPOINT_LOG
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(log, indent=2, default=str) + "\n")
    return new


def validation_status(e: dict[str, Any], log: dict[str, Any]) -> dict[str, str]:
    """Financial validation status of one experiment from its recorded looks (never from interim p-values)."""
    eid = e["experiment_id"]
    mine = [x for x in log.get("entries", []) if x["experiment_id"] == eid]
    if not e.get("started_at"):
        return {"code": "NOT_STARTED", "text": "not started"}
    conf = next((x for x in mine if x["checkpoint"] == "confirmatory"), None)
    if conf is not None:
        sig = (conf.get("result") or {}).get("significant")
        return {"code": "READY_FOR_CONFIRMATORY_TEST" if sig is None else "CONFIRMATORY_TEST_DONE",
                "text": "confirmatory test recorded - apply the financial acceptance criteria (PROSPECTIVE_VALIDATION_PROTOCOL.md)"}
    if any((x.get("result") or {}).get("futility") for x in mine):
        return {"code": "FUTILITY", "text": "evidence of negative expectancy at a futility look (non-binding; owner decides on retirement)"}
    n, days = int(e.get("closed_trades") or 0), float(e.get("days_elapsed") or 0)
    n_conf = int(e.get("confirmatory_trades") or 200)
    return {"code": "COLLECTING", "text": f"NOT VALIDATED - collecting evidence: day {days:.1f} of >= 90, {n} of {n_conf} "
                                         "closed trades for the single confirmatory test"}
