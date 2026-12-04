"""Chronological splits with purging/embargo, walk-forward windows and the locked holdout."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class PurgedSplit:
    train_idx: np.ndarray
    test_idx: np.ndarray
    purged: int


def purged_chronological_split(
    dates: pd.Series | pd.DatetimeIndex, test_start: datetime, label_horizon: int,
    embargo: int = 0,
) -> PurgedSplit:
    """Rows before ``test_start`` train, rows from ``test_start`` test.

    A training label at row t uses prices up to row t+label_horizon. Those last ``label_horizon``
    training rows therefore overlap the test period and are purged, plus an optional embargo.
    """
    d = pd.DatetimeIndex(dates)
    pos = np.arange(len(d))
    is_test = d >= pd.Timestamp(test_start)
    test_idx = pos[is_test]
    train_idx = pos[~is_test]
    drop = label_horizon + embargo
    purged = min(drop, len(train_idx))
    if purged:
        train_idx = train_idx[:-purged]
    return PurgedSplit(train_idx, test_idx, purged)


def purge_tail(n_rows: int, label_horizon: int) -> np.ndarray:
    """Indices to keep when the window's final labels would reach beyond the window end."""
    keep = max(0, n_rows - label_horizon)
    return np.arange(keep)


@dataclass(frozen=True)
class WalkForwardWindow:
    train_start: datetime
    train_end: datetime  # exclusive
    test_start: datetime
    test_end: datetime  # exclusive


def walk_forward_windows(
    start: datetime, end: datetime, train_days: int, test_days: int, step_days: int | None = None
) -> Iterator[WalkForwardWindow]:
    step = timedelta(days=step_days or test_days)
    test_start = start + timedelta(days=train_days)
    while test_start < end:
        test_end = min(test_start + timedelta(days=test_days), end)
        yield WalkForwardWindow(test_start - timedelta(days=train_days), test_start, test_start, test_end)
        test_start += step


class HoldoutLock:
    """Append-only access log for the locked final holdout.

    The holdout may be evaluated, but each evaluation is recorded with the config hash. Evaluating
    it again with a *different* configuration indicates tuning on the holdout; the report flags it
    and the research gate is marked as contaminated.
    """

    def __init__(self, path: Path) -> None:
        self.path = path

    def entries(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text().splitlines() if line.strip()]

    def record(self, config_hash: str, label: str) -> dict[str, Any]:
        prior = self.entries()
        distinct = {e["config_hash"] for e in prior} | {config_hash}
        entry = {
            "ts": datetime.now(UTC).isoformat(),
            "config_hash": config_hash,
            "label": label,
            "prior_evaluations": len(prior),
            "distinct_configs_evaluated": len(distinct),
            "contaminated": len(distinct) > 1,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a") as fh:
            fh.write(json.dumps(entry) + "\n")
        return entry

    def is_contaminated(self) -> bool:
        return len({e["config_hash"] for e in self.entries()}) > 1


def config_hash(*objs: Any) -> str:
    payload = json.dumps(objs, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode()).hexdigest()[:16]
