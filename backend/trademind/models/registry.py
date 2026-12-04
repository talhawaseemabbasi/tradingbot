"""Append-only model registry (JSONL) with per-pair promotion state.

Every candidate - promoted or rejected - is recorded with its data range, row counts, feature
hash, hyperparameters, library versions, evaluation metrics and decision. The strategy consults
the registry to refuse predictions from a model that was never approved.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

try:  # POSIX advisory locking; on Windows (use Docker/WSL2) appends are best-effort
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]


def library_versions() -> dict[str, str]:
    import importlib.metadata as md

    out = {"python": platform.python_version(), "platform": f"{platform.system()}-{platform.machine()}"}
    for name in ("freqtrade", "lightgbm", "scikit-learn", "pandas", "numpy", "datasieve", "ccxt"):
        try:
            out[name] = md.version(name)
        except md.PackageNotFoundError:
            out[name] = "not-installed"
    return out


def hash_frame(df: Any) -> str:
    """Stable content hash of a pandas DataFrame (values + columns + index)."""
    import pandas as pd

    h = hashlib.sha256()
    h.update(",".join(map(str, df.columns)).encode())
    h.update(pd.util.hash_pandas_object(df, index=True).to_numpy().tobytes())
    return h.hexdigest()[:20]


class ModelRegistry:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.log_path = self.root / "trademind_registry.jsonl"
        self.state_path = self.root / "trademind_promotion_state.json"

    def _locked_append(self, record: dict[str, Any]) -> None:
        with self.log_path.open("a") as fh:
            if fcntl is not None:
                fcntl.flock(fh, fcntl.LOCK_EX)
            fh.write(json.dumps(record, default=str) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
            if fcntl is not None:
                fcntl.flock(fh, fcntl.LOCK_UN)

    def state(self) -> dict[str, Any]:
        if not self.state_path.exists():
            return {}
        try:
            return json.loads(self.state_path.read_text())
        except json.JSONDecodeError:
            return {}  # treated as "nothing approved" -> fail closed

    def _write_state(self, state: dict[str, Any]) -> None:
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=2, default=str))
        os.replace(tmp, self.state_path)

    def record(self, pair: str, decision: str, payload: dict[str, Any]) -> dict[str, Any]:
        rec = {"ts": datetime.now(UTC).isoformat(), "pair": pair, "decision": decision, **payload}
        self._locked_append(rec)
        state = self.state()
        entry = state.get(pair, {})
        if decision == "promoted":
            entry["approved_trained_ts"] = payload.get("trained_ts")
            entry["approved_at"] = rec["ts"]
            entry["metrics"] = payload.get("candidate_metrics")
            entry.pop("last_rejection_at", None)
        else:
            entry["last_rejection_at"] = rec["ts"]
            entry["last_rejection_reasons"] = payload.get("reasons")
        state[pair] = entry
        self._write_state(state)
        return rec

    def approved_trained_ts(self, pair: str) -> int | None:
        v = self.state().get(pair, {}).get("approved_trained_ts")
        return int(v) if v is not None else None

    def last_rejection(self, pair: str) -> datetime | None:
        v = self.state().get(pair, {}).get("last_rejection_at")
        return datetime.fromisoformat(v) if v else None

    def history(self, limit: int = 200) -> list[dict[str, Any]]:
        if not self.log_path.exists():
            return []
        lines = self.log_path.read_text().splitlines()[-limit:]
        return [json.loads(x) for x in lines if x.strip()]
