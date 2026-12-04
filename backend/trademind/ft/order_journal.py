"""Write-ahead order journal, client order ids and authoritative reconciliation (LIVE exchange orders only).

Why: Freqtrade 2026.11 never retries ``create_order`` (good) but lets ccxt invent a random client order id, so after a
timeout, a crash or a lost response nobody can tell whether the order exists. This module closes that gap:

1. Every exchange order request gets a TradeMind client order id (Binance ``newClientOrderId``, <= 36 chars) that is
   written durably to this journal BEFORE the request is sent (write-ahead). An entry is NOT sent if the journal
   cannot be written (fail closed). Exits/stops are still sent (never trap a position) but entries become blocked.
2. The outcome is recorded: ACKNOWLEDGED (exchange order id), REJECTED (explicit exchange error response) or
   AMBIGUOUS (timeout, network error, unparseable response, crash before the response).
3. ``reconcile`` resolves AMBIGUOUS orders from the exchange's own records by client order id - never by resending:
   * NOT_PLACED only on converging evidence (V5): >= 3 "not found" lookups, each >= settle_s apart, spanning >= 5 min,
     all after Binance's receive window, AND the account's order history (allOrders since the submission) contains no
     order with this client id. One "not found" alone never proves a failed submission (delayed visibility);
   * found and known to Freqtrade -> TRACKED;
   * found, unknown to Freqtrade and still open: an ENTRY (buy) is cancelled automatically (risk-reducing);
     an EXIT/STOP (sell) is NEVER cancelled - it may be the position's protection - -> ORPHAN_PROTECTIVE (entries
     blocked, operator alerted; Freqtrade usually adopts it via handle_onexchange_order -> TRACKED);
     no fill -> ORPHAN_CANCELLED; any fill -> ORPHAN_FILL (entries stay blocked, operator alerted);
   * an exit/stop that filled but Freqtrade does not know yet -> AWAIT_FREQTRADE (Freqtrade's own
     handle_onexchange_order normally adopts it); still unknown after exit_grace_s -> ORPHAN_FILL.
   Anything unresolved keeps new entries blocked. The journal never places an order on its own; the only automatic
   exchange action is cancelling an orphaned OPEN order, which cannot create exposure.

Dry-run/backtest never call ccxt create_order, so this code is inert there (it is installed only in live mode).
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
import threading
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

SENDING, ACKNOWLEDGED, REJECTED, AMBIGUOUS = "sending", "acknowledged", "rejected", "ambiguous"
NOT_FOUND_ONCE, NOT_PLACED, TRACKED = "not_found_once", "not_placed", "tracked"
ORPHAN_CANCELLED, AWAIT_FREQTRADE, ORPHAN_FILL, ORPHAN_OPEN = "orphan_cancelled", "await_freqtrade", "orphan_fill", "orphan_open"
ORPHAN_PROTECTIVE = "orphan_protective"  # unknown resting SELL (exit/stop): never auto-cancelled
NOT_PLACED_MIN_LOOKUPS, NOT_PLACED_MIN_SPAN_S = 3, 300.0
HISTORY_PAGE = 1000  # Binance allOrders maximum page size
RESOLVED_OPERATOR = "resolved_operator"
FINAL = {REJECTED, NOT_PLACED, TRACKED, ORPHAN_CANCELLED, RESOLVED_OPERATOR}
BLOCKING = {AMBIGUOUS, NOT_FOUND_ONCE, AWAIT_FREQTRADE, ORPHAN_FILL, ORPHAN_OPEN, ORPHAN_PROTECTIVE}
COID_RE = re.compile(r"^[.A-Z:/a-z0-9_-]{1,36}$")  # Binance spot newClientOrderId


def _iso(d: datetime) -> str:
    return d.astimezone(UTC).isoformat()


def _parse(s: str) -> datetime:
    d = datetime.fromisoformat(s)
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def order_purpose(side: str, otype: str, params: dict[str, Any]) -> str:
    if any(k in params for k in ("stopPrice", "triggerPrice", "stopLossPrice")) or "stop" in str(otype).lower():
        return "stoploss"
    return "entry" if side == "buy" else "exit"  # spot, long-only


def _ccxt() -> Any:
    import ccxt

    return ccxt


def classify(exc: BaseException) -> str:
    """REJECTED only when the exchange explicitly answered with an error; everything else is AMBIGUOUS."""
    ccxt = _ccxt()
    if isinstance(exc, (ccxt.BadResponse, ccxt.DuplicateOrderId)):
        return AMBIGUOUS  # a response we cannot trust / an order with this id may already exist
    if isinstance(exc, ccxt.ExchangeError):
        return REJECTED
    return AMBIGUOUS  # RequestTimeout, NetworkError, DDoSProtection, ExchangeNotAvailable, unknown


class JournalUnavailableError(Exception):
    """Raised (as a ccxt.InvalidOrder subclass at runtime) when an ENTRY cannot be journaled: the order is not sent."""


def _refusal(msg: str) -> Exception:
    ccxt = _ccxt()

    class OrderRefusedByJournal(ccxt.InvalidOrder, JournalUnavailableError):  # Freqtrade -> InvalidOrderException
        pass

    return OrderRefusedByJournal(msg)


class OrderJournal:
    def __init__(self, path: Path | str, prefix: str = "tm") -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.prefix = prefix[:6]
        self.degraded: str | None = None
        self._lock = threading.RLock()  # Freqtrade's REST API thread can submit orders concurrently with the main loop
        self._c = sqlite3.connect(self.path, isolation_level=None, check_same_thread=False, timeout=10)
        self._c.row_factory = sqlite3.Row
        if self.path != ":memory:":
            self._c.execute("PRAGMA journal_mode=WAL")
        self._c.execute("PRAGMA synchronous=FULL")
        self._c.execute(
            "CREATE TABLE IF NOT EXISTS orders (coid TEXT PRIMARY KEY, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, "
            "symbol TEXT, side TEXT, otype TEXT, amount REAL, price REAL, purpose TEXT, state TEXT NOT NULL, "
            "exchange_order_id TEXT, exchange_status TEXT, filled REAL, error TEXT, note TEXT, lookups INTEGER DEFAULT 0, "
            "last_lookup_at TEXT)")
        self._c.execute("CREATE INDEX IF NOT EXISTS orders_state ON orders(state)")
        cols = {r[1] for r in self._c.execute("PRAGMA table_info(orders)")}
        for col, typ in (("not_found_count", "INTEGER DEFAULT 0"), ("first_not_found_at", "TEXT"), ("alerted", "INTEGER DEFAULT 0")):
            if col not in cols:  # forward-compatible schema migration
                self._c.execute(f"ALTER TABLE orders ADD COLUMN {col} {typ}")

    # ------------------------------------------------------------------ writes
    def new_coid(self) -> str:
        coid = f"{self.prefix}-{uuid.uuid4().hex[:24]}"
        assert COID_RE.match(coid)
        return coid

    def begin(self, coid: str, symbol: str, side: str, otype: str, amount: float, price: float | None, purpose: str,
              now: datetime) -> None:
        if not COID_RE.match(coid):
            raise ValueError("invalid client order id")
        with self._lock:
            self._c.execute("INSERT INTO orders (coid, created_at, updated_at, symbol, side, otype, amount, price, purpose, state) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?)", (coid, _iso(now), _iso(now), symbol, side, otype, amount, price,
                                                         purpose, SENDING))

    def set_state(self, coid: str, state: str, now: datetime, **fields: Any) -> None:
        cols = ", ".join(f"{k} = ?" for k in fields)
        with self._lock:
            self._c.execute(f"UPDATE orders SET state = ?, updated_at = ?{', ' + cols if cols else ''} WHERE coid = ?",
                        (state, _iso(now), *fields.values(), coid))

    def acknowledged(self, coid: str, order: dict[str, Any], now: datetime) -> None:
        self.set_state(coid, ACKNOWLEDGED, now, exchange_order_id=str(order.get("id")), exchange_status=order.get("status"),
                       filled=float(order.get("filled") or 0.0))

    def failed(self, coid: str, exc: BaseException, now: datetime) -> str:
        state = classify(exc)
        self.set_state(coid, state, now, error=f"{type(exc).__name__}: {str(exc)[:200]}")
        return state

    def mark_startup(self, now: datetime) -> int:
        """Rows still SENDING at process start: the process died between journaling and the exchange response."""
        cur = self._c.execute("UPDATE orders SET state = ?, updated_at = ?, note = 'process restarted during submission' "
                              "WHERE state = ?", (AMBIGUOUS, _iso(now), SENDING))
        return int(cur.rowcount or 0)

    def resolve_operator(self, coid: str, note: str, now: datetime) -> None:
        self.set_state(coid, RESOLVED_OPERATOR, now, note=f"operator: {note}"[:300])

    # ------------------------------------------------------------------ reads
    def get(self, coid: str) -> dict[str, Any] | None:
        with self._lock:
            r = self._c.execute("SELECT * FROM orders WHERE coid = ?", (coid,)).fetchone()
        return dict(r) if r else None

    def rows(self, states: tuple[str, ...] | set[str] | None = None) -> list[dict[str, Any]]:
        with self._lock:
            if states:
                q = f"SELECT * FROM orders WHERE state IN ({','.join('?' * len(states))}) ORDER BY created_at"
                return [dict(r) for r in self._c.execute(q, tuple(states))]
            return [dict(r) for r in self._c.execute("SELECT * FROM orders ORDER BY created_at")]

    def blocking_reasons(self, now: datetime, settle_s: float = 60.0) -> list[str]:
        out = [f"order_journal_degraded:{self.degraded}"] if self.degraded else []
        for r in self.rows(BLOCKING | {SENDING}):
            if r["state"] == SENDING and (now - _parse(r["created_at"])).total_seconds() < settle_s:
                continue  # in flight right now
            out.append(f"order_{r['state']}:{r['symbol']}:{r['coid']}")
        return out


def install(api: Any, journal: OrderJournal, clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
    """Wrap the ccxt client's create_order (used by Freqtrade for entries, exits and exchange stop-losses)."""
    if getattr(api, "_tm_journal_installed", False):
        return
    orig = api.create_order

    def create_order(symbol: str, type: str, side: str, amount: float, price: float | None = None,  # noqa: A002
                     params: dict[str, Any] | None = None) -> Any:
        p = dict(params or {})
        purpose = order_purpose(side, type, p)
        coid = p.pop("clientOrderId", None) or p.get("newClientOrderId") or journal.new_coid()
        p["newClientOrderId"] = coid
        try:
            journal.begin(coid, symbol, side, type, amount, price, purpose, clock())
        except Exception as exc:
            if purpose == "entry":
                logger.critical("order journal unavailable - entry NOT sent for %s: %s", symbol, exc)
                raise _refusal(f"order journal unavailable ({exc.__class__.__name__}); entry not sent") from exc
            journal.degraded = f"journal write failed before {purpose} ({exc.__class__.__name__})"
            logger.critical("order journal unavailable - %s for %s sent anyway (positions must stay exitable)", purpose, symbol)
        try:
            order = orig(symbol, type, side, amount, price, p)
        except Exception as exc:
            try:
                state = journal.failed(coid, exc, clock())
            except Exception as jexc:  # noqa: BLE001
                state = AMBIGUOUS
                journal.degraded = f"journal write failed after an order error ({jexc.__class__.__name__})"
            logger.error("exchange order %s %s %s -> %s (%s); it will NOT be retried", coid, side, symbol, state,
                         exc.__class__.__name__)
            raise
        try:
            journal.acknowledged(coid, order, clock())
        except Exception as exc:  # never raise after a successful send: Freqtrade must record the order
            journal.degraded = f"journal write failed after an acknowledged order ({exc.__class__.__name__})"
            logger.critical("order %s acknowledged by the exchange but not journaled: %s", coid, exc)
        return order

    api.create_order = create_order
    api._tm_journal_installed = True
    api._tm_journal_wrapper = create_order


def is_installed(api: Any) -> bool:
    """True only if the wrapper is still the function Freqtrade will call (guards against a replaced client)."""
    return bool(getattr(api, "_tm_journal_installed", False)) and getattr(api, "create_order", None) is \
        getattr(api, "_tm_journal_wrapper", object())


def _seen_in_history(api: Any, symbol: str, coid: str, created: datetime) -> bool | None:
    """Independent check via the account's order history (Binance allOrders). None = could not check."""
    try:
        since = int(created.timestamp() * 1000) - 60_000
        orders = api.fetch_orders(symbol, since, HISTORY_PAGE)
    except Exception:  # noqa: BLE001
        return None
    orders = orders or []
    if any((o.get("clientOrderId") or (o.get("info") or {}).get("clientOrderId")) == coid for o in orders):
        return True
    if len(orders) >= HISTORY_PAGE:
        return None  # a full page: later orders may be cut off (pagination) -> cannot prove absence
    return False


def reconcile(api: Any, journal: OrderJournal, known_order_ids: set[str], now: datetime, settle_s: float = 60.0,
              exit_grace_s: float = 1800.0, lookup_alert_s: float = 1800.0) -> list[dict[str, Any]]:
    """Resolve uncertain journal rows from the exchange's own order records. Returns events (for alerts/intents)."""
    ccxt = _ccxt()
    events: list[dict[str, Any]] = []
    for r in journal.rows({SENDING, ACKNOWLEDGED, AMBIGUOUS, NOT_FOUND_ONCE, AWAIT_FREQTRADE, ORPHAN_OPEN, ORPHAN_PROTECTIVE}):
        coid, sym, age = r["coid"], r["symbol"], (now - _parse(r["created_at"])).total_seconds()
        if r["state"] == ACKNOWLEDGED and r["exchange_order_id"] in known_order_ids:
            journal.set_state(coid, TRACKED, now)
            continue
        if age < settle_s:
            continue  # in flight / Freqtrade has not committed its DB yet
        if r["state"] == NOT_FOUND_ONCE and r["last_lookup_at"] and \
                (now - _parse(r["last_lookup_at"])).total_seconds() < settle_s:
            continue
        try:
            o = api.fetch_order(r["exchange_order_id"] or "", sym, {"origClientOrderId": coid})
        except ccxt.OrderNotFound:
            looked = int(r["lookups"] or 0) + 1
            if r["state"] in (ACKNOWLEDGED, ORPHAN_PROTECTIVE):
                journal.set_state(coid, AMBIGUOUS, now, lookups=looked, last_lookup_at=_iso(now),
                                  note="order known to exist is not found by client id - needs review")
                events.append({"kind": "inconsistent", "coid": coid, "symbol": sym, "purpose": r["purpose"]})
                continue
            nf = int(r.get("not_found_count") or 0) + 1
            first = r.get("first_not_found_at") or _iso(now)
            span = (now - _parse(first)).total_seconds()
            if nf >= NOT_PLACED_MIN_LOOKUPS and span >= NOT_PLACED_MIN_SPAN_S:
                seen = _seen_in_history(api, sym, coid, _parse(r["created_at"]))
                if seen is False:
                    journal.set_state(coid, NOT_PLACED, now, lookups=looked, last_lookup_at=_iso(now), not_found_count=nf,
                                      first_not_found_at=first,
                                      note=f"not found on {nf} lookups over {span / 60:.0f} min and absent from order history")
                    events.append({"kind": "not_placed", "coid": coid, "symbol": sym, "purpose": r["purpose"]})
                    continue
                if seen is True:  # history shows it although direct lookup does not: contradictory -> human
                    journal.set_state(coid, AMBIGUOUS, now, lookups=looked, last_lookup_at=_iso(now), not_found_count=nf,
                                      first_not_found_at=first, note="lookup says not found but order history lists it")
                    events.append({"kind": "inconsistent", "coid": coid, "symbol": sym, "purpose": r["purpose"]})
                    continue
            journal.set_state(coid, NOT_FOUND_ONCE, now, lookups=looked, last_lookup_at=_iso(now), not_found_count=nf,
                              first_not_found_at=first)
            continue
        except Exception as exc:  # lookup itself failed: stay uncertain, never resend
            looked = int(r["lookups"] or 0) + 1
            journal.set_state(coid, r["state"] if r["state"] != SENDING else AMBIGUOUS, now, lookups=looked,
                              last_lookup_at=_iso(now), note=f"lookup failed: {type(exc).__name__}")
            if age >= lookup_alert_s:
                events.append({"kind": "unresolved", "coid": coid, "symbol": sym, "purpose": r["purpose"],
                               "detail": f"order status unknown for {age / 60:.0f} min ({type(exc).__name__})"})
            continue
        oid, status, filled = str(o.get("id")), o.get("status"), float(o.get("filled") or 0.0)
        if oid in known_order_ids:
            journal.set_state(coid, TRACKED, now, exchange_order_id=oid, exchange_status=status, filled=filled)
            events.append({"kind": "tracked", "coid": coid, "symbol": sym, "purpose": r["purpose"]})
            continue
        if status == "open" and r["purpose"] != "entry":
            # A resting SELL unknown to Freqtrade may be the only protection of a position: never cancel it here.
            journal.set_state(coid, ORPHAN_PROTECTIVE, now, exchange_order_id=oid, exchange_status=status, filled=filled,
                              note="resting exit/stop order unknown to Freqtrade - kept (protective); review required")
            if not int(r.get("alerted") or 0) and age >= exit_grace_s:
                journal.set_state(coid, ORPHAN_PROTECTIVE, now, alerted=1)
                events.append({"kind": "orphan_protective", "coid": coid, "symbol": sym, "purpose": r["purpose"],
                               "detail": "unknown resting sell order kept on the exchange; operator must decide"})
            continue
        if status == "open":
            try:
                api.cancel_order(oid, sym)
                o = api.fetch_order(oid, sym)
                status, filled = o.get("status"), float(o.get("filled") or 0.0)
            except Exception as exc:  # noqa: BLE001
                journal.set_state(coid, ORPHAN_OPEN, now, exchange_order_id=oid, exchange_status=status, filled=filled,
                                  note=f"orphan open order; cancel failed: {type(exc).__name__}")
                events.append({"kind": "orphan_open", "coid": coid, "symbol": sym, "purpose": r["purpose"],
                               "detail": "unknown open order could not be cancelled"})
                continue
        if filled <= 0:
            journal.set_state(coid, ORPHAN_CANCELLED, now, exchange_order_id=oid, exchange_status=status, filled=0.0,
                              note="orphan order without fill (cancelled/expired)")
            events.append({"kind": "orphan_cancelled", "coid": coid, "symbol": sym, "purpose": r["purpose"]})
        elif r["purpose"] in ("exit", "stoploss") and age < exit_grace_s:
            journal.set_state(coid, AWAIT_FREQTRADE, now, exchange_order_id=oid, exchange_status=status, filled=filled,
                              note="filled exit/stop unknown to Freqtrade; waiting for Freqtrade to adopt it")
        else:
            journal.set_state(coid, ORPHAN_FILL, now, exchange_order_id=oid, exchange_status=status, filled=filled,
                              note="filled order unknown to Freqtrade - operator review required")
            events.append({"kind": "orphan_fill", "coid": coid, "symbol": sym, "purpose": r["purpose"],
                           "detail": json.dumps({"order_id": oid, "filled": filled, "status": status})})
    return events


def startup_and_install(api: Any, path: Path, now: datetime) -> OrderJournal:
    j = OrderJournal(path)
    n = j.mark_startup(now)
    if n:
        logger.warning("order journal: %d order(s) were mid-submission at the last shutdown -> AMBIGUOUS", n)
    install(api, j)
    return j


__all__ = ["OrderJournal", "install", "is_installed", "reconcile", "classify", "order_purpose", "startup_and_install",
           "BLOCKING", "FINAL"]
