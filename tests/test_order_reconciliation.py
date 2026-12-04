"""V4 adversarial tests: write-ahead order journal, client order ids and automatic order reconciliation.

No network, no exchange, no real orders. A fake ccxt client reproduces the exchange behaviours that matter: timeouts
after the order was (or was not) accepted, lost responses, partial fills, unexpected cancellation, lookups by client
order id, lookup failures, process restarts mid-submission and journal (database) failures.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import ccxt
import pytest
from test_strategy_adapter import NOW, PRICE, _db, confirm, make, stake  # noqa: F401

from trademind.ft import order_journal as OJ

T0 = datetime(2027, 1, 5, 12, 0, tzinfo=UTC)


class FakeExchange:
    """Minimal ccxt-like client. ``mode`` controls what happens to the next create_order call."""

    def __init__(self) -> None:
        self.orders: dict[str, dict[str, Any]] = {}  # exchange id -> order
        self.by_coid: dict[str, str] = {}
        self.calls: list[tuple[str, Any]] = []
        self.mode = "ok"  # ok | timeout_after_accept | timeout_before_accept | reject | bad_response | partial_open
        self.lookup_error: Exception | None = None
        self.cancel_error: Exception | None = None
        self.fill_on_cancel = 0.0
        self._n = 0
        self.invisible_lookups = 0  # delayed visibility: the first N lookups of an accepted order say "not found"
        self.history_error: Exception | None = None
        self.history_extra: list[dict[str, Any]] = []
        self.base_balance: float | None = None  # spot: sells may not exceed the free base balance

    def fetch_orders(self, symbol: str, since: int | None = None, limit: int | None = None) -> list[dict[str, Any]]:
        self.calls.append(("history", symbol))
        if self.history_error:
            raise self.history_error
        return [dict(o) for o in self.orders.values()] + list(self.history_extra)

    def create_order(self, symbol: str, type: str, side: str, amount: float, price: float | None = None,  # noqa: A002
                     params: dict[str, Any] | None = None) -> dict[str, Any]:
        params = params or {}
        self.calls.append(("create", params.get("newClientOrderId")))
        if self.mode == "reject":
            raise ccxt.InsufficientFunds("binance Account has insufficient balance")
        if self.mode == "timeout_before_accept":
            raise ccxt.RequestTimeout("read timeout")
        if self.base_balance is not None and side == "sell":
            if amount > self.base_balance + 1e-12:
                raise ccxt.InsufficientFunds("binance Account has insufficient balance for requested action.")
            self.base_balance -= amount
        if self.base_balance is not None and side == "buy" and type == "market":
            self.base_balance += amount
        self._n += 1
        oid = str(1000 + self._n)
        status, filled = ("open", amount * 0.4) if self.mode == "partial_open" else \
            ("open", 0.0) if type == "limit" else ("closed", amount)
        o = {"id": oid, "clientOrderId": params.get("newClientOrderId"), "symbol": symbol, "side": side, "type": type,
             "amount": amount, "filled": filled, "status": status}
        self.orders[oid] = o
        self.by_coid[params["newClientOrderId"]] = oid
        if self.mode == "timeout_after_accept":
            raise ccxt.RequestTimeout("read timeout (order WAS accepted)")
        if self.mode == "bad_response":
            raise ccxt.BadResponse("unparseable body")
        return dict(o)

    def fetch_order(self, oid: str, symbol: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self.calls.append(("fetch", (params or {}).get("origClientOrderId") or oid))
        if self.lookup_error:
            raise self.lookup_error
        coid = (params or {}).get("origClientOrderId")
        if coid and self.invisible_lookups > 0:
            self.invisible_lookups -= 1
            raise ccxt.OrderNotFound("binance Order does not exist.")
        key = self.by_coid.get(coid) if coid else oid
        if key not in self.orders:
            raise ccxt.OrderNotFound("binance Order does not exist.")
        return dict(self.orders[key])

    def cancel_order(self, oid: str, symbol: str) -> dict[str, Any]:
        self.calls.append(("cancel", oid))
        if self.cancel_error:
            raise self.cancel_error
        o = self.orders[oid]
        o["filled"] = max(o["filled"], self.fill_on_cancel)
        o["status"] = "canceled"
        return dict(o)


class Clock:
    def __init__(self) -> None:
        self.t = T0

    def __call__(self) -> datetime:
        return self.t


@pytest.fixture()
def env(tmp_path: Path) -> tuple[FakeExchange, OJ.OrderJournal, Clock]:
    ex, clock = FakeExchange(), Clock()
    j = OJ.OrderJournal(tmp_path / "order_journal.sqlite")
    OJ.install(ex, j, clock=clock)
    return ex, j, clock


def _send(ex: FakeExchange, side: str = "buy", otype: str = "market", params: dict[str, Any] | None = None) -> Any:
    return ex.create_order("BTC/USDT", otype, side, 0.001, None, params or {})


def test_every_order_gets_a_journaled_binance_client_order_id(env: Any) -> None:
    ex, j, _ = env
    o = _send(ex)
    coid = o["clientOrderId"]
    assert OJ.COID_RE.match(coid) and len(coid) <= 36 and coid.startswith("tm-")
    row = j.get(coid)
    assert row["state"] == OJ.ACKNOWLEDGED and row["exchange_order_id"] == o["id"] and row["purpose"] == "entry"
    assert not j.blocking_reasons(T0)


def test_timeout_is_ambiguous_never_retried_and_blocks_entries(env: Any) -> None:
    ex, j, _ = env
    ex.mode = "timeout_after_accept"
    with pytest.raises(ccxt.RequestTimeout):
        _send(ex)
    assert [c for c in ex.calls if c[0] == "create"].__len__() == 1  # no automatic resend
    (row,) = j.rows()
    assert row["state"] == OJ.AMBIGUOUS
    assert any(r.startswith("order_ambiguous:BTC/USDT") for r in j.blocking_reasons(T0))


def test_explicit_exchange_rejection_is_definitive_and_does_not_block(env: Any) -> None:
    ex, j, _ = env
    ex.mode = "reject"
    with pytest.raises(ccxt.InsufficientFunds):
        _send(ex)
    assert j.rows()[0]["state"] == OJ.REJECTED and not j.blocking_reasons(T0)


def test_unparseable_response_is_treated_as_ambiguous(env: Any) -> None:
    ex, j, _ = env
    ex.mode = "bad_response"
    with pytest.raises(ccxt.BadResponse):
        _send(ex)
    assert j.rows()[0]["state"] == OJ.AMBIGUOUS


def test_lost_confirmation_of_a_filled_entry_becomes_orphan_fill_and_stays_blocked(env: Any) -> None:
    ex, j, clock = env
    ex.mode = "timeout_after_accept"
    with pytest.raises(ccxt.RequestTimeout):
        _send(ex)
    assert OJ.reconcile(ex, j, set(), T0 + timedelta(seconds=10)) == []  # inside the settle window: wait
    ev = OJ.reconcile(ex, j, set(), T0 + timedelta(seconds=90))
    assert [e["kind"] for e in ev] == ["orphan_fill"]
    assert j.rows()[0]["state"] == OJ.ORPHAN_FILL and j.blocking_reasons(T0 + timedelta(minutes=5))
    assert ("create", None) not in ex.calls and sum(c[0] == "create" for c in ex.calls) == 1


def _lookups(ex: Any, j: Any, secs: list[int], known: set[str] | None = None) -> list[str]:
    kinds: list[str] = []
    for t in secs:
        kinds += [e["kind"] for e in OJ.reconcile(ex, j, known or set(), T0 + timedelta(seconds=t))]
    return kinds


def test_order_never_reached_exchange_is_resolved_only_on_converging_evidence(env: Any) -> None:
    ex, j, _ = env
    ex.mode = "timeout_before_accept"
    with pytest.raises(ccxt.RequestTimeout):
        _send(ex)
    assert _lookups(ex, j, [90, 160]) == []  # two "not found" answers prove nothing (delayed visibility)
    assert j.rows()[0]["state"] == OJ.NOT_FOUND_ONCE and j.blocking_reasons(T0 + timedelta(seconds=160))
    assert _lookups(ex, j, [230]) == []  # 3 lookups but spanning < 5 minutes: still blocked
    assert _lookups(ex, j, [400]) == ["not_placed"]  # >= 3 lookups over >= 5 min AND absent from order history
    row = j.rows()[0]
    assert row["state"] == OJ.NOT_PLACED and row["not_found_count"] == 4 and not j.blocking_reasons(T0 + timedelta(seconds=400))
    assert ("history", "BTC/USDT") in ex.calls and sum(c[0] == "create" for c in ex.calls) == 1


def test_a_single_not_found_never_proves_failure_delayed_visibility(env: Any) -> None:
    ex, j, _ = env
    ex.mode = "timeout_after_accept"
    ex.invisible_lookups = 2  # the exchange accepted the order but does not show it yet
    with pytest.raises(ccxt.RequestTimeout):
        _send(ex)
    assert _lookups(ex, j, [90, 160]) == []
    assert j.rows()[0]["state"] == OJ.NOT_FOUND_ONCE
    kinds = _lookups(ex, j, [230])  # now visible: filled entry unknown to Freqtrade
    assert kinds == ["orphan_fill"] and j.rows()[0]["state"] == OJ.ORPHAN_FILL  # never NOT_PLACED


def test_order_history_listing_the_order_contradicts_not_found_and_escalates(env: Any) -> None:
    ex, j, _ = env
    ex.mode = "timeout_before_accept"
    with pytest.raises(ccxt.RequestTimeout):
        _send(ex)
    coid = j.rows()[0]["coid"]
    ex.history_extra = [{"id": "999", "clientOrderId": coid, "status": "closed", "filled": 0.001}]
    assert _lookups(ex, j, [90, 160, 230, 400]) == ["inconsistent"]
    assert j.rows()[0]["state"] == OJ.AMBIGUOUS and j.blocking_reasons(T0 + timedelta(seconds=400))


def test_unavailable_order_history_keeps_entries_blocked(env: Any) -> None:
    ex, j, _ = env
    ex.mode = "timeout_before_accept"
    with pytest.raises(ccxt.RequestTimeout):
        _send(ex)
    ex.history_error = ccxt.NetworkError("down")
    assert _lookups(ex, j, [90, 160, 230, 400, 500]) == []
    assert j.rows()[0]["state"] == OJ.NOT_FOUND_ONCE and j.blocking_reasons(T0 + timedelta(seconds=500))


def test_ambiguous_order_found_and_known_to_freqtrade_is_tracked(env: Any) -> None:
    ex, j, _ = env
    ex.mode = "timeout_after_accept"
    with pytest.raises(ccxt.RequestTimeout):
        _send(ex)
    oid = next(iter(ex.orders))
    ev = OJ.reconcile(ex, j, {oid}, T0 + timedelta(seconds=90))
    assert [e["kind"] for e in ev] == ["tracked"] and j.rows()[0]["state"] == OJ.TRACKED and not j.blocking_reasons(T0)


def test_orphan_open_order_without_fill_is_cancelled_automatically(env: Any) -> None:
    ex, j, _ = env
    ex.mode = "timeout_after_accept"
    with pytest.raises(ccxt.RequestTimeout):
        _send(ex, otype="limit")
    ev = OJ.reconcile(ex, j, set(), T0 + timedelta(seconds=90))
    assert ("cancel", next(iter(ex.orders))) in ex.calls
    assert [e["kind"] for e in ev] == ["orphan_cancelled"] and j.rows()[0]["state"] == OJ.ORPHAN_CANCELLED
    assert not j.blocking_reasons(T0 + timedelta(seconds=90))


def test_partial_fill_on_orphan_is_cancelled_and_escalated(env: Any) -> None:
    ex, j, _ = env
    ex.mode = "partial_open"
    o = _send(ex, otype="limit")  # acknowledged, but Freqtrade never recorded it (crash before its DB commit)
    ev = OJ.reconcile(ex, j, set(), T0 + timedelta(seconds=90))
    assert ("cancel", o["id"]) in ex.calls and [e["kind"] for e in ev] == ["orphan_fill"]
    assert j.get(o["clientOrderId"])["filled"] == pytest.approx(0.0004)


def test_cancel_failure_on_orphan_open_order_keeps_entries_blocked(env: Any) -> None:
    ex, j, _ = env
    ex.mode = "timeout_after_accept"
    with pytest.raises(ccxt.RequestTimeout):
        _send(ex, otype="limit")
    ex.cancel_error = ccxt.NetworkError("disconnected")
    ev = OJ.reconcile(ex, j, set(), T0 + timedelta(seconds=90))
    assert [e["kind"] for e in ev] == ["orphan_open"] and j.blocking_reasons(T0 + timedelta(seconds=90))


def test_unexpected_cancellation_after_acknowledgement_with_no_fill_is_harmless(env: Any) -> None:
    ex, j, _ = env
    o = _send(ex, otype="limit")
    ex.orders[o["id"]]["status"] = "canceled"  # exchange cancelled it; Freqtrade crashed before recording it
    ev = OJ.reconcile(ex, j, set(), T0 + timedelta(seconds=90))
    assert [e["kind"] for e in ev] == ["orphan_cancelled"] and not j.blocking_reasons(T0 + timedelta(seconds=90))


def test_filled_exit_unknown_to_freqtrade_waits_for_adoption_then_escalates(env: Any) -> None:
    ex, j, _ = env
    ex.mode = "timeout_after_accept"
    with pytest.raises(ccxt.RequestTimeout):
        _send(ex, side="sell")
    assert OJ.reconcile(ex, j, set(), T0 + timedelta(seconds=90)) == []
    assert j.rows()[0]["state"] == OJ.AWAIT_FREQTRADE and j.blocking_reasons(T0 + timedelta(seconds=90))
    oid = next(iter(ex.orders))
    OJ.reconcile(ex, j, {oid}, T0 + timedelta(minutes=5))  # Freqtrade's handle_onexchange_order adopted it
    assert j.rows()[0]["state"] == OJ.TRACKED and not j.blocking_reasons(T0 + timedelta(minutes=5))


def test_filled_exit_never_adopted_escalates_after_grace(env: Any) -> None:
    ex, j, _ = env
    ex.mode = "timeout_after_accept"
    with pytest.raises(ccxt.RequestTimeout):
        _send(ex, side="sell")
    OJ.reconcile(ex, j, set(), T0 + timedelta(seconds=90))
    ev = OJ.reconcile(ex, j, set(), T0 + timedelta(minutes=31))
    assert [e["kind"] for e in ev] == ["orphan_fill"]


def test_stoploss_orders_are_journaled_with_their_purpose(env: Any) -> None:
    ex, j, _ = env
    o = ex.create_order("BTC/USDT", "STOP_LOSS_LIMIT", "sell", 0.001, 90.0, {"stopPrice": 91.0})
    assert j.get(o["clientOrderId"])["purpose"] == "stoploss"


def test_restart_during_submission_marks_order_ambiguous_and_blocks(tmp_path: Path) -> None:
    db = tmp_path / "order_journal.sqlite"
    j = OJ.OrderJournal(db)
    j.begin(j.new_coid(), "BTC/USDT", "buy", "market", 0.001, None, "entry", T0)  # journaled, then the process died
    j2 = OJ.OrderJournal(db)  # restart
    assert j2.mark_startup(T0 + timedelta(minutes=2)) == 1
    assert j2.rows()[0]["state"] == OJ.AMBIGUOUS and j2.blocking_reasons(T0 + timedelta(minutes=2))


def test_lookup_failure_never_resends_and_alerts_after_threshold(env: Any) -> None:
    ex, j, _ = env
    ex.mode = "timeout_after_accept"
    with pytest.raises(ccxt.RequestTimeout):
        _send(ex)
    ex.lookup_error = ccxt.ExchangeNotAvailable("disconnected")
    assert OJ.reconcile(ex, j, set(), T0 + timedelta(minutes=5)) == []
    ev = OJ.reconcile(ex, j, set(), T0 + timedelta(minutes=31))
    assert [e["kind"] for e in ev] == ["unresolved"] and j.rows()[0]["state"] == OJ.AMBIGUOUS
    assert sum(c[0] == "create" for c in ex.calls) == 1 and j.rows()[0]["lookups"] == 2


def test_duplicate_client_order_id_is_never_sent_twice(env: Any) -> None:
    ex, j, _ = env
    o = _send(ex)
    with pytest.raises(OJ.JournalUnavailableError):  # same id again -> journal refuses -> entry not sent
        _send(ex, params={"newClientOrderId": o["clientOrderId"]})
    assert sum(c[0] == "create" for c in ex.calls) == 1


def test_journal_database_failure_refuses_entries_but_still_sends_exits(tmp_path: Path) -> None:
    ex, clock = FakeExchange(), Clock()
    j = OJ.OrderJournal(tmp_path / "j.sqlite")
    OJ.install(ex, j, clock=clock)
    j._c.close()  # database interruption
    with pytest.raises(ccxt.InvalidOrder):  # Freqtrade maps this to InvalidOrderException: no trade, bot keeps running
        _send(ex)
    assert not [c for c in ex.calls if c[0] == "create"]  # entry NOT sent
    o = _send(ex, side="sell")  # an exit must still go out
    assert o["status"] == "closed" and j.degraded


def test_journal_failure_after_acknowledgement_never_hides_the_order(tmp_path: Path) -> None:
    ex, clock = FakeExchange(), Clock()
    j = OJ.OrderJournal(tmp_path / "j.sqlite")
    OJ.install(ex, j, clock=clock)
    real = j.acknowledged

    def broken(*a: Any, **k: Any) -> None:
        raise sqlite3.OperationalError("disk I/O error")

    j.acknowledged = broken  # type: ignore[method-assign]
    o = _send(ex)  # returned to Freqtrade so it records the trade
    assert o["id"] and j.degraded and j.blocking_reasons(T0)
    j.acknowledged = real  # type: ignore[method-assign]


def test_operator_resolution_clears_the_block(env: Any) -> None:
    ex, j, _ = env
    ex.mode = "timeout_after_accept"
    with pytest.raises(ccxt.RequestTimeout):
        _send(ex)
    OJ.reconcile(ex, j, set(), T0 + timedelta(seconds=90))
    coid = j.rows()[0]["coid"]
    j.resolve_operator(coid, "sold the orphan BTC manually on the exchange", T0 + timedelta(hours=1))
    assert not j.blocking_reasons(T0 + timedelta(hours=1))


def test_installation_is_idempotent(env: Any) -> None:
    ex, j, _ = env
    OJ.install(ex, j)
    o = _send(ex)
    assert len(j.rows()) == 1 and o["clientOrderId"].startswith("tm-")


# ---------------------------------------------------------------- strategy integration (Freqtrade strategy object)

@pytest.mark.freqtrade
def test_strategy_blocks_entries_while_journal_is_uncertain_and_dry_run_is_unaffected(tmp_path: Path) -> None:
    s = make(tmp_path)
    assert getattr(s, "order_journal", None) is None  # dry-run: no journal, no behaviour change
    assert s._journal_blocks(T0) == []
    j = OJ.OrderJournal(tmp_path / "oj.sqlite")
    j.begin(j.new_coid(), "BTC/USDT", "buy", "market", 0.001, None, "entry", T0)
    j.mark_startup(T0)
    s.order_journal = j  # as installed in live mode
    assert stake(s) == 0.0 and confirm(s, 0.001) is False
    j.resolve_operator(j.rows()[0]["coid"], "checked on exchange: not placed", T0)
    assert stake(s) > 0.0


@pytest.mark.freqtrade
def test_live_reconcile_cancels_intent_when_exchange_proves_entry_never_placed(tmp_path: Path) -> None:
    from types import SimpleNamespace

    from trademind.risk.state import INTENT_CANCELLED

    s = make(tmp_path)
    st = stake(s)
    assert confirm(s, st / PRICE)  # intent submitted; the order request then timed out before reaching Binance
    ex = FakeExchange()
    j = OJ.OrderJournal(tmp_path / "oj.sqlite")
    OJ.install(ex, j, clock=lambda: NOW)
    ex.mode = "timeout_before_accept"
    with pytest.raises(ccxt.RequestTimeout):
        _send(ex)
    s.order_journal, s.tm_runmode = j, "live"
    s._live_recon = {"last": NOW + timedelta(days=1), "pending": {}, "alerted": set()}  # skip the 15-min full check
    s.dp._exchange = SimpleNamespace(_api=ex)
    for sec in (90, 160, 230, 400):
        s._live_reconcile(NOW + timedelta(seconds=sec))
    assert j.rows()[0]["state"] == OJ.NOT_PLACED
    assert [i["status"] for i in s.risk.store.intents(pair="BTC/USDT")][-1] == INTENT_CANCELLED


@pytest.mark.freqtrade
def test_signal_audit_records_candles_without_entry_signal(tmp_path: Path) -> None:
    """V4 regression: enter_long is NaN on candles without a signal; int(NaN) used to drop the audit row (AI shadow)."""
    import numpy as np
    import pandas as pd

    s = make(tmp_path)
    before = len(s.risk.store.query("SELECT * FROM signals"))
    df = pd.DataFrame({"date": [pd.Timestamp("2027-01-05 12:00", tz="UTC")], "enter_long": [np.nan], "do_predict": [np.nan],
                       "pred": [0.001]})
    s.record_signal(df, "BTC/USDT", "pred")
    rows = s.risk.store.query("SELECT * FROM signals")
    assert len(rows) == before + 1


# ---------------------------------------------------------------- V5 execution safety review
def test_orphan_resting_stop_loss_is_never_cancelled(env: Any) -> None:
    ex, j, _ = env
    ex.mode = "timeout_after_accept"
    with pytest.raises(ccxt.RequestTimeout):
        ex.create_order("BTC/USDT", "limit", "sell", 0.001, 90.0, {"stopPrice": 91.0})  # exchange stop, response lost
    kinds = _lookups(ex, j, [90])
    assert not [c for c in ex.calls if c[0] == "cancel"]  # protection stays on the exchange
    row = j.rows()[0]
    assert row["purpose"] == "stoploss" and row["state"] == OJ.ORPHAN_PROTECTIVE and kinds == []
    assert j.blocking_reasons(T0 + timedelta(seconds=90))  # new entries blocked meanwhile
    assert _lookups(ex, j, [31 * 60]) == ["orphan_protective"]  # operator alerted once after the grace period
    assert _lookups(ex, j, [40 * 60]) == []


def test_orphan_resting_exit_adopted_by_freqtrade_becomes_tracked(env: Any) -> None:
    ex, j, _ = env
    ex.mode = "timeout_after_accept"
    with pytest.raises(ccxt.RequestTimeout):
        _send(ex, side="sell", otype="limit")
    _lookups(ex, j, [90])
    assert j.rows()[0]["state"] == OJ.ORPHAN_PROTECTIVE
    _lookups(ex, j, [200], known={next(iter(ex.orders))})  # handle_onexchange_order adopted it
    assert j.rows()[0]["state"] == OJ.TRACKED and not j.blocking_reasons(T0 + timedelta(seconds=200))


def test_orphan_open_entry_is_still_cancelled(env: Any) -> None:
    ex, j, _ = env
    ex.mode = "timeout_after_accept"
    with pytest.raises(ccxt.RequestTimeout):
        _send(ex, otype="limit")
    assert _lookups(ex, j, [90]) == ["orphan_cancelled"] and [c for c in ex.calls if c[0] == "cancel"]


def test_concurrent_submissions_get_unique_ids_and_complete_journal(env: Any) -> None:
    import threading

    ex, j, _ = env
    errors: list[BaseException] = []

    def worker() -> None:
        try:
            for _ in range(25):
                _send(ex, otype="limit")
        except BaseException as e:  # noqa: BLE001
            errors.append(e)

    ts = [threading.Thread(target=worker) for _ in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    rows = j.rows()
    assert not errors and len(rows) == 200 and len({r["coid"] for r in rows}) == 200
    assert all(r["state"] == OJ.ACKNOWLEDGED for r in rows)


def test_protective_exit_during_journal_outage_cannot_oversell_on_spot(tmp_path: Path) -> None:
    ex, clock = FakeExchange(), Clock()
    ex.base_balance = 0.0
    j = OJ.OrderJournal(tmp_path / "j.sqlite")
    OJ.install(ex, j, clock=clock)
    _send(ex)  # entry buys 0.001 BTC
    j._c.close()  # database interruption
    o = _send(ex, side="sell")  # protective exit still goes out
    assert o["status"] == "closed" and ex.base_balance == pytest.approx(0.0)
    with pytest.raises(ccxt.InsufficientFunds):  # a duplicate/retried exit is rejected by the exchange (spot)
        _send(ex, side="sell")
    assert ex.base_balance == pytest.approx(0.0) and j.degraded


def test_emergency_market_exit_is_journaled_as_exit(env: Any) -> None:
    ex, j, _ = env
    o = _send(ex, side="sell", otype="market")
    assert j.get(o["clientOrderId"])["purpose"] == "exit" and j.get(o["clientOrderId"])["state"] == OJ.ACKNOWLEDGED


def test_is_installed_detects_a_replaced_client_method(env: Any) -> None:
    ex, j, _ = env
    assert OJ.is_installed(ex)
    ex.create_order = lambda *a, **k: None  # e.g. a library re-initialised the client
    assert not OJ.is_installed(ex)


@pytest.mark.freqtrade
def test_freqtrade_production_order_paths_go_through_the_journal(tmp_path: Path) -> None:
    """Freqtrade's REAL Binance.create_order (entries, exits, emergency exits) and create_stoploss call the wrapped client."""
    from freqtrade.enums import RunMode
    from freqtrade.exchange import Binance

    cfg = {"exchange": {"name": "binance", "key": "", "secret": "", "ccxt_config": {}, "ccxt_async_config": {},
                        "enable_ws": False, "pair_whitelist": ["BTC/USDT"]},
           "dry_run": False, "trading_mode": "spot", "margin_mode": "", "stake_currency": "USDT", "runmode": RunMode.LIVE}
    exch = Binance(cfg, validate=False, load_leverage_tiers=False)  # no network: markets are set by hand below
    exch._api.set_markets([{
        "id": "BTCUSDT", "symbol": "BTC/USDT", "base": "BTC", "quote": "USDT", "baseId": "BTC", "quoteId": "USDT",
        "active": True, "type": "spot", "spot": True, "margin": False, "swap": False, "future": False, "option": False,
        "contract": False, "precision": {"amount": 0.00001, "price": 0.01}, "info": {}, "contractSize": None,
        "limits": {"amount": {"min": 0.00001}, "cost": {"min": 5}, "price": {}}, "linear": None, "inverse": None}])
    exch._markets = exch._api.markets
    fake = FakeExchange()
    exch._api.create_order = fake.create_order  # transport stub underneath ccxt's client object
    j = OJ.OrderJournal(tmp_path / "j.sqlite")
    OJ.install(exch._api, j)
    exch.create_order(pair="BTC/USDT", ordertype="market", side="buy", amount=0.001, rate=100.0, leverage=1.0)
    exch.create_order(pair="BTC/USDT", ordertype="market", side="sell", amount=0.001, rate=100.0, leverage=1.0)
    exch.create_stoploss(pair="BTC/USDT", amount=0.001, stop_price=90.0, side="sell", leverage=1.0,
                         order_types={"stoploss": "limit", "stoploss_on_exchange_limit_ratio": 0.99})
    rows = j.rows()
    assert [r["purpose"] for r in rows] == ["entry", "exit", "stoploss"]
    assert all(r["state"] == OJ.ACKNOWLEDGED for r in rows)
    assert [c[1] for c in fake.calls if c[0] == "create"] == [r["coid"] for r in rows]  # ids reached the exchange call
    assert OJ.is_installed(exch._api)


@pytest.mark.freqtrade
def test_strategy_blocks_entries_if_the_journal_wrapper_is_missing(tmp_path: Path) -> None:
    from types import SimpleNamespace

    s = make(tmp_path)
    j = OJ.OrderJournal(tmp_path / "oj.sqlite")
    s.order_journal = j
    s.dp._exchange = SimpleNamespace(_api=FakeExchange())  # journal NOT installed on this client
    assert "order_journal_not_installed_on_exchange_client" in s._journal_blocks(T0)
    assert stake(s) == 0.0
