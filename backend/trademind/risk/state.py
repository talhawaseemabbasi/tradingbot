"""Persistent risk state, entry intents, audit log, signals, events and equity samples.

SQLite with WAL so the read-only API can read while the bot writes. A ``":memory:"`` path is
used during backtesting so the same code path is exercised without touching disk.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS intents (
    intent_id TEXT PRIMARY KEY,
    pair TEXT NOT NULL,
    candle_ts TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    status TEXT NOT NULL,
    approved_stake REAL NOT NULL,
    approved_amount REAL NOT NULL,
    risk_amount REAL NOT NULL,
    stop_frac REAL NOT NULL,
    trade_id INTEGER,
    order_id TEXT,
    updated_at TEXT NOT NULL,
    note TEXT
);
CREATE INDEX IF NOT EXISTS idx_intents_pair ON intents(pair, status);
CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    pair TEXT NOT NULL,
    stage TEXT NOT NULL,
    approved INTEGER NOT NULL,
    reasons TEXT NOT NULL,
    details TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    severity TEXT NOT NULL,
    kind TEXT NOT NULL,
    message TEXT NOT NULL,
    details TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS signals (
    pair TEXT NOT NULL,
    candle_ts TEXT NOT NULL,
    prediction REAL,
    threshold REAL,
    do_predict INTEGER,
    signal INTEGER NOT NULL,
    model_ts TEXT,
    details TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    PRIMARY KEY (pair, candle_ts)
);
CREATE TABLE IF NOT EXISTS equity (
    ts TEXT PRIMARY KEY,
    equity REAL NOT NULL,
    realized REAL NOT NULL,
    unrealized REAL NOT NULL,
    fees REAL NOT NULL,
    hwm REAL NOT NULL,
    drawdown REAL NOT NULL
);
"""

# Intent lifecycle. "submitted" without a matching trade after restart => unknown state.
INTENT_APPROVED = "approved"
INTENT_SUBMITTED = "submitted"
INTENT_FILLED = "filled"
INTENT_CANCELLED = "cancelled"
INTENT_EXPIRED = "expired"
INTENT_UNRESOLVED = "unresolved"
OPEN_INTENT_STATES = (INTENT_APPROVED, INTENT_SUBMITTED, INTENT_UNRESOLVED)


def utcnow() -> datetime:
    return datetime.now(UTC)


def iso(ts: datetime) -> str:
    if ts.tzinfo is None:
        raise ValueError("naive datetime passed to risk state; all timestamps must be UTC-aware")
    return ts.astimezone(UTC).isoformat()


def parse_iso(value: str) -> datetime:
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


class RiskStateStore:
    def __init__(self, path: str | Path = ":memory:", read_only: bool = False) -> None:
        self.path = str(path)
        self._lock = threading.RLock()
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        if read_only and self.path != ":memory:":
            uri = f"file:{self.path}?mode=ro"
            self._conn = sqlite3.connect(uri, uri=True, check_same_thread=False, timeout=10)
        else:
            self._conn = sqlite3.connect(self.path, check_same_thread=False, timeout=10)
            if self.path != ":memory:":
                self._conn.execute("PRAGMA journal_mode=WAL")
                self._conn.execute("PRAGMA synchronous=FULL")
            self._conn.executescript(SCHEMA)
        self._conn.row_factory = sqlite3.Row

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ---------------- key/value ----------------
    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            row = self._conn.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
        return default if row is None else json.loads(row["value"])

    def set(self, key: str, value: Any, now: datetime | None = None) -> None:
        with self.tx() as c:
            c.execute(
                "INSERT INTO kv(key, value, updated_at) VALUES(?,?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                (key, json.dumps(value, default=str), iso(now or utcnow())),
            )

    def delete(self, key: str) -> None:
        with self.tx() as c:
            c.execute("DELETE FROM kv WHERE key=?", (key,))

    def all_kv(self) -> dict[str, Any]:
        with self._lock:
            rows = self._conn.execute("SELECT key, value FROM kv").fetchall()
        return {r["key"]: json.loads(r["value"]) for r in rows}

    # ---------------- intents ----------------
    def upsert_intent(self, **fields: Any) -> None:
        cols = list(fields)
        placeholders = ",".join("?" for _ in cols)
        updates = ",".join(f"{c}=excluded.{c}" for c in cols if c != "intent_id")
        with self.tx() as c:
            c.execute(
                f"INSERT INTO intents({','.join(cols)}) VALUES({placeholders}) "
                f"ON CONFLICT(intent_id) DO UPDATE SET {updates}",
                tuple(fields[c] for c in cols),
            )

    def get_intent(self, intent_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM intents WHERE intent_id=?", (intent_id,)
            ).fetchone()
        return dict(row) if row else None

    def intents(self, pair: str | None = None, statuses: tuple[str, ...] | None = None) -> list[dict[str, Any]]:
        q = "SELECT * FROM intents WHERE 1=1"
        args: list[Any] = []
        if pair is not None:
            q += " AND pair=?"
            args.append(pair)
        if statuses:
            q += f" AND status IN ({','.join('?' for _ in statuses)})"
            args.extend(statuses)
        q += " ORDER BY created_at"
        with self._lock:
            rows = self._conn.execute(q, args).fetchall()
        return [dict(r) for r in rows]

    def set_intent_status(
        self, intent_id: str, status: str, now: datetime, note: str | None = None, **extra: Any
    ) -> None:
        sets = ["status=?", "updated_at=?"]
        args: list[Any] = [status, iso(now)]
        if note is not None:
            sets.append("note=?")
            args.append(note)
        for k, v in extra.items():
            if k not in ("trade_id", "order_id"):
                raise ValueError(f"unsupported intent field {k}")
            sets.append(f"{k}=?")
            args.append(v)
        args.append(intent_id)
        with self.tx() as c:
            c.execute(f"UPDATE intents SET {','.join(sets)} WHERE intent_id=?", args)

    # ---------------- audit ----------------
    def log_decision(
        self, ts: datetime, pair: str, stage: str, approved: bool, reasons: list[str] | tuple[str, ...],
        details: dict[str, Any] | None = None,
    ) -> None:
        with self.tx() as c:
            c.execute(
                "INSERT INTO decisions(ts, pair, stage, approved, reasons, details) VALUES(?,?,?,?,?,?)",
                (iso(ts), pair, stage, int(approved), json.dumps(list(reasons)),
                 json.dumps(details or {}, default=str)),
            )

    def log_event(
        self, ts: datetime, severity: str, kind: str, message: str, details: dict[str, Any] | None = None
    ) -> None:
        with self.tx() as c:
            c.execute(
                "INSERT INTO events(ts, severity, kind, message, details) VALUES(?,?,?,?,?)",
                (iso(ts), severity, kind, message, json.dumps(details or {}, default=str)),
            )

    def record_signal(
        self, pair: str, candle_ts: datetime, prediction: float | None, threshold: float | None,
        do_predict: int | None, signal: bool, model_ts: str | None, details: dict[str, Any], now: datetime,
    ) -> None:
        with self.tx() as c:
            c.execute(
                "INSERT INTO signals(pair, candle_ts, prediction, threshold, do_predict, signal, model_ts, "
                "details, recorded_at) VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(pair, candle_ts) DO UPDATE SET "
                "prediction=excluded.prediction, threshold=excluded.threshold, do_predict=excluded.do_predict, "
                "signal=excluded.signal, model_ts=excluded.model_ts, details=excluded.details, "
                "recorded_at=excluded.recorded_at",
                (pair, iso(candle_ts), prediction, threshold, do_predict, int(signal), model_ts,
                 json.dumps(details, default=str), iso(now)),
            )

    def record_equity(
        self, ts: datetime, equity: float, realized: float, unrealized: float, fees: float,
        hwm: float, drawdown: float,
    ) -> None:
        with self.tx() as c:
            c.execute(
                "INSERT OR REPLACE INTO equity(ts, equity, realized, unrealized, fees, hwm, drawdown) "
                "VALUES(?,?,?,?,?,?,?)",
                (iso(ts), equity, realized, unrealized, fees, hwm, drawdown),
            )

    def query(self, sql: str, args: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        """Read-only helper for the API/status CLI. Only SELECT statements are allowed."""
        if not sql.lstrip().upper().startswith("SELECT"):
            raise ValueError("query() only allows SELECT")
        with self._lock:
            rows = self._conn.execute(sql, args).fetchall()
        return [dict(r) for r in rows]
