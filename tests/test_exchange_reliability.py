"""V3 Phase 11 - adversarial execution-reliability tests (no network, no exchange, no real orders).

Complements test_risk_engine.py / test_strategy_adapter.py (duplicate prevention, unknown orders, partial fills,
restart reconciliation, kill switch) with the failure modes found while auditing Freqtrade 2026.11's order path:
* create_order is NOT retried by Freqtrade, so a timeout can leave an order whose outcome is unknown;
* Freqtrade passes no deterministic clientOrderId (ccxt generates a random one), so an ambiguous order cannot be
  looked up by client id after a crash - TradeMind must fail closed instead (intent -> unresolved -> entries blocked).
"""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from freqtrade.enums import RunMode
from test_strategy_adapter import NOW, PRICE, FakeDP, FakeWallets, _db, _fake_trade, analyzed, confirm, make, stake  # noqa: F401

from trademind.risk.state import INTENT_UNRESOLVED

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.freqtrade


def test_freqtrade_does_not_retry_order_creation_on_timeout() -> None:
    """A retried create_order after a timeout could duplicate a filled order. Pin Freqtrade's behaviour."""
    import ccxt
    from freqtrade.exceptions import TemporaryError
    from freqtrade.exchange import Exchange

    calls: list[Any] = []

    def boom(*a: Any, **k: Any) -> None:
        calls.append(a)
        raise ccxt.RequestTimeout("read timeout")

    fake = SimpleNamespace(
        _config={"dry_run": False}, _api=SimpleNamespace(create_order=boom, options={}), _ft_has={},
        _get_params=lambda *a, **k: {}, amount_to_precision=lambda pair, amt: amt, _amount_to_contracts=lambda pair, amt: amt,
        _order_needs_price=lambda side, ot: False, price_to_precision=lambda pair, r: r, _lev_prep=lambda *a, **k: None)
    with pytest.raises(TemporaryError):
        Exchange.create_order(fake, pair="BTC/USDT", ordertype="market", side="buy", amount=0.001, rate=PRICE, leverage=1.0)  # type: ignore[arg-type]
    assert len(calls) == 1, "create_order must never be retried automatically"
    assert not hasattr(Exchange.create_order, "__wrapped__")  # no @retrier wrapper


def test_freqtrade_sends_no_deterministic_client_order_id() -> None:
    """Freqtrade does not set clientOrderId; ccxt fills a random one. Documented in docs/EXCHANGE_RELIABILITY.md."""
    import inspect

    from freqtrade.exchange import Exchange

    src = inspect.getsource(Exchange.create_order) + inspect.getsource(Exchange._get_params)
    assert "clientOrderId" not in src and "newClientOrderId" not in src


def test_second_confirm_for_same_pair_is_rejected_while_first_is_pending(tmp_path: Path) -> None:
    s = make(tmp_path)
    st = stake(s)
    assert confirm(s, st / PRICE)
    assert confirm(s, st / PRICE) is False  # e.g. a second loop iteration before Freqtrade recorded the trade
    assert stake(s) == 0.0


def test_live_ambiguous_order_timeout_becomes_unresolved_and_blocks_all_entries(tmp_path: Path) -> None:
    s = make(tmp_path)
    st = stake(s)
    assert confirm(s, st / PRICE)  # intent submitted; the exchange call then timed out -> no Freqtrade trade exists
    s.tm_runmode = "live"
    s._sweep_intents(NOW + timedelta(minutes=10))  # still within the entry-order age: wait, do not guess
    assert not s.risk.store.intents(statuses=(INTENT_UNRESOLVED,))
    s._sweep_intents(NOW + timedelta(minutes=s.risk_cfg.max_entry_order_age_minutes + 1))
    unresolved = s.risk.store.intents(statuses=(INTENT_UNRESOLVED,))
    assert len(unresolved) == 1 and unresolved[0]["pair"] == "BTC/USDT"
    kinds = [r["kind"] for r in s.risk.store.query("SELECT kind FROM events WHERE severity='critical'")]
    assert "unresolved_intent" in kinds
    snap = s._snapshot(NOW + timedelta(minutes=40))
    assert "unresolved_intents" in s.risk.global_block_reasons(NOW + timedelta(minutes=40), snap)
    s.tm_runmode = "dry_run"
    assert stake(s) == 0.0  # every pair blocked until a human resolves it (tm.py resolve-intent) and the bot reconciles


def test_dry_run_ambiguous_intent_is_released_not_blocking(tmp_path: Path) -> None:
    """In dry-run nothing can exist on an exchange, so a missing simulated trade is simply cancelled."""
    s = make(tmp_path)
    assert confirm(s, stake(s) / PRICE)
    s._sweep_intents(NOW + timedelta(minutes=3))
    assert not s.risk.store.intents(statuses=(INTENT_UNRESOLVED,))
    statuses = {r["status"] for r in s.risk.store.query("SELECT status FROM intents")}
    assert statuses == {"cancelled"}


def test_exchange_disconnection_blocks_entries_but_protective_exits_still_work(tmp_path: Path) -> None:
    s = make(tmp_path)
    s.dp.orderbook_ok = False  # order book / ticker unreachable
    assert stake(s) == 0.0 and confirm(s, 0.0005) is False
    t = _fake_trade(30, stop=0.01)
    assert s.custom_exit(pair="BTC/USDT", trade=t, current_time=NOW, current_rate=98.5, current_profit=-0.018) == "stop_gap_exit"
    sl = s.custom_stoploss(pair="BTC/USDT", trade=t, current_time=NOW, current_rate=100.0, current_profit=0.0, after_fill=True)
    assert sl == pytest.approx(0.01, abs=1e-9)


@pytest.mark.parametrize("cfg", ["config.paper.json", "config.live.example.json"])
def test_protective_exchange_stops_and_market_emergency_exits_configured(cfg: str) -> None:
    c = json.loads((ROOT / cfg).read_text())
    ot = c["order_types"]
    assert ot["stoploss_on_exchange"] is True and ot["emergency_exit"] == "market" and ot["exit"] == "market"
    assert c["cancel_open_orders_on_exit"] is False  # a bot stop/crash leaves exchange stop orders in place
    assert c["unfilledtimeout"]["entry"] <= 30 and c["position_adjustment_enable"] is False
    assert c["trading_mode"] == "spot" and c.get("margin_mode", "") in ("", None)


def test_experiment_account_refuses_to_run_live(tmp_path: Path) -> None:
    import sys

    sys.path.insert(0, str(ROOT / "user_data" / "strategies"))
    from TradeMindV2Strategy import TradeMindV2Strategy

    from trademind.decision import frozen_hash

    e = {"id": "x", "experiment_id": "EXP_T_v1", "version": "v1", "family": "C_breakout", "tf": "1h",
         "params": {"n": 55, "vz_min": 1.5, "stop_atr": 2.0}, "allowed_regimes": [], "relative_momentum": False,
         "active_from": None, "active_to": None, "mode": "experiment"}
    e["frozen_hash"] = frozen_hash(e)
    reg = tmp_path / "reg.json"
    reg.write_text(json.dumps({"strategies": [e]}))
    from freqtrade.enums import CandleType

    cfg = json.loads((ROOT / "config.paper.json").read_text())
    cfg.update(dry_run=False, candle_type_def=CandleType.SPOT)
    cfg["freqai"]["enabled"] = False
    cfg["trademind"].update(state_dir=str(tmp_path / "state"), notifications=False, experiment_account=True,
                            strategy_registry=str(reg), research_gates=str(tmp_path / "none.json"))
    s = TradeMindV2Strategy(cfg)
    s.dp = FakeDP(analyzed(), RunMode.LIVE)
    s.wallets = FakeWallets()
    s.bot_start()
    assert s.v2_approved == []
    assert any("experiment accounts are dry-run/backtest only" in b for b in s._process_blocks)


def test_testnet_checker_refuses_mainnet_and_missing_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys

    import ccxt

    sys.path.insert(0, str(ROOT / "scripts"))
    import testnet_check as T

    with pytest.raises(SystemExit, match="REFUSING"):
        T.assert_sandbox(ccxt.binance({"apiKey": "k", "secret": "s"}))  # mainnet endpoints
    sb = ccxt.binance({"apiKey": "k", "secret": "s"})
    sb.set_sandbox_mode(True)
    T.assert_sandbox(sb)
    monkeypatch.delenv("BINANCE_TESTNET_API_KEY", raising=False)
    monkeypatch.delenv("BINANCE_TESTNET_API_SECRET", raising=False)
    with pytest.raises(SystemExit, match="not set"):
        T.make_client()
    with pytest.raises(SystemExit, match="--execute"):
        T.run(execute=False)
    assert len(T.cid()) <= 36  # Binance newClientOrderId limit
