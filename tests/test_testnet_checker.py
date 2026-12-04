"""V6 regression tests for scripts/testnet_check.py (offline; no network, no keys, no orders)."""

from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import ccxt
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import testnet_check as T  # noqa: E402

from trademind.ft import order_journal as OJ  # noqa: E402

T0 = datetime(2027, 1, 5, 12, 0, tzinfo=UTC)
MARKET = {"precision": {"amount": 1e-05}, "limits": {"cost": {"min": 5.0}}}


class FakeTestnet:
    """Account with test-generated and unrelated orders/fills; enforces Binance's 0.00001 lot step like ccxt."""

    def __init__(self, fills: list[tuple[str, str, float, float]], open_orders: list[dict[str, Any]] | None = None,
                 px: float = 48000.0, n_history: int | None = None) -> None:
        self.fills = fills  # (order_id, side, amount, fee_in_base)
        self.open = open_orders or []
        self.px = px
        self.cancelled: list[str] = []
        self.created: list[tuple[str, float]] = []
        self.n_history = n_history

    def amount_to_precision(self, symbol: str, x: float) -> str:
        q = int(x / 1e-05 + 1e-9) * 1e-05
        if q <= 0:
            raise ccxt.InvalidOrder("binance amount of BTC/USDT must be greater than minimum amount precision of 0.00001")
        return f"{q:.5f}"

    def fetch_orders(self, symbol: str, since: int, limit: int) -> list[dict[str, Any]]:
        ids = {f[0] for f in self.fills}
        out = [{"id": i, "clientOrderId": ("tmtest" if not i.startswith("x") else "web_") + i} for i in ids]
        return out if self.n_history is None else [{"id": str(k), "clientOrderId": "web"} for k in range(self.n_history)]

    def fetch_my_trades(self, symbol: str, since: int, limit: int) -> list[dict[str, Any]]:
        return [{"order": i, "side": s, "amount": a, "fee": {"currency": "BTC", "cost": f}} for i, s, a, f in self.fills]

    def fetch_open_orders(self, symbol: str) -> list[dict[str, Any]]:
        return [o for o in self.open if o["id"] not in self.cancelled]

    def cancel_order(self, oid: str, symbol: str) -> None:
        self.cancelled.append(oid)

    def fetch_ticker(self, symbol: str) -> dict[str, float]:
        return {"last": self.px}

    def create_order(self, symbol: str, type: str, side: str, amount: float, price: Any, params: dict[str, Any]) -> dict[str, Any]:  # noqa: A002
        self.created.append((side, amount))
        self.fills.append((f"sell{len(self.created)}", side, amount, 0.0))
        return {"id": "s"}


def test_exchange_error_extracts_binance_code_and_message_only() -> None:
    e = ccxt.BadRequest('binance {"code":-1013,"msg":"Filter failure: NOTIONAL"}')
    assert T.exchange_error(e) == {"type": "BadRequest", "code": -1013, "msg": "Filter failure: NOTIONAL"}
    e2 = ccxt.InvalidOrder("binance Filter failure: PERCENT_PRICE_BY_SIDE")
    assert T.exchange_error(e2)["code"] is None and "PERCENT_PRICE_BY_SIDE" in T.exchange_error(e2)["msg"]


def test_floor_qty_never_raises_on_dust() -> None:
    ex = FakeTestnet([])
    assert T.floor_qty(ex, 0.00000999, 1e-05) == 0.0  # the V5 cleanup crashed here (ccxt InvalidOrder)
    assert T.floor_qty(ex, 0.00016 + 0.00001, 1e-05) == pytest.approx(0.00017)
    assert T.floor_qty(ex, 0.0001599, 1e-05) == pytest.approx(0.00015)


def test_cleanup_reports_dust_separately_instead_of_failing() -> None:
    ex = FakeTestnet([("1", "buy", 0.00016, 0.0), ("2", "sell", 0.00015, 0.0)])  # the actual V5 residue
    out = T.cleanup(ex, T0, MARKET)
    assert out["status"] == "dust_only" and out["remaining_test_exposure_base"] == pytest.approx(1e-05)
    assert ex.created == [] and "dust_note" in out  # no invalid below-minimum sell attempted


def test_cleanup_sells_only_tradable_test_exposure_once_and_touches_only_test_orders() -> None:
    ex = FakeTestnet([("1", "buy", 0.0003, 0.0), ("x9", "buy", 5.0, 0.0)],  # x9 = unrelated (not a test order)
                     open_orders=[{"id": "a", "clientOrderId": "tmtest123"}, {"id": "b", "clientOrderId": "web_manual"}])
    out = T.cleanup(ex, T0, MARKET)
    assert ex.cancelled == ["a"]  # the unrelated order "b" is never cancelled
    assert ex.created == [("sell", pytest.approx(0.0003))] and out["status"] == "clean"  # unrelated 5 BTC untouched


def test_cleanup_unresolved_when_history_is_incomplete() -> None:
    ex = FakeTestnet([("1", "buy", 0.00016, 0.0)], n_history=1000)
    assert T.cleanup(ex, T0, MARKET)["status"] == "unresolved"


def test_cleanup_failure_is_never_hidden_behind_all_passed() -> None:
    class Broken(FakeTestnet):
        def fetch_open_orders(self, symbol: str) -> list[dict[str, Any]]:
            raise ccxt.NetworkError("down")

    out = T.cleanup(Broken([]), T0, MARKET)
    assert out["status"] == "unresolved" and out["error"]["type"] == "NetworkError"


def test_journal_history_check_treats_a_full_page_as_inconclusive() -> None:
    class Api:
        def fetch_orders(self, symbol: str, since: int, limit: int) -> list[dict[str, Any]]:
            return [{"clientOrderId": f"web{k}"} for k in range(limit)]

    assert OJ._seen_in_history(Api(), "BTC/USDT", "tm-abc", T0) is None
    assert OJ._seen_in_history(type("A", (), {"fetch_orders": lambda self, s, t, n: []})(), "BTC/USDT", "tm-abc", T0) is False


def test_production_reconcile_never_resolves_within_five_real_minutes(tmp_path: Path) -> None:
    """Rapid repeated lookups (as in the V5 24-second run, but on the real clock) can never reach NOT_PLACED."""
    class NotFound:
        def fetch_order(self, *a: Any) -> None:
            raise ccxt.OrderNotFound("binance Order does not exist.")

        def fetch_orders(self, *a: Any) -> list[dict[str, Any]]:
            return []

    j = OJ.OrderJournal(tmp_path / "j.sqlite")
    c = j.new_coid()
    j.begin(c, "BTC/USDT", "buy", "market", 0.001, None, "entry", T0)
    j.set_state(c, OJ.AMBIGUOUS, T0)
    for s in range(61, 300, 5):  # a lookup every 5 s for almost 5 minutes
        OJ.reconcile(NotFound(), j, set(), T0 + timedelta(seconds=s))
    assert j.get(c)["state"] == OJ.NOT_FOUND_ONCE and j.get(c)["not_found_count"] <= 4  # spacing rule respected
