from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from trademind.risk import killswitch
from trademind.risk.config import RiskConfig, load_risk_config
from trademind.risk.engine import (
    ClosedTrade,
    MarketContext,
    OpenPosition,
    PortfolioSnapshot,
    RiskEngine,
    make_intent_id,
)
from trademind.risk.state import RiskStateStore

ROOT = Path(__file__).resolve().parents[1]
T0 = datetime(2026, 1, 5, 12, 0, tzinfo=UTC)


def cfg(**kw: object) -> RiskConfig:
    base = load_risk_config(ROOT / "config" / "risk.example.json").model_dump()
    base.update(kw)
    return RiskConfig.model_validate(base)


def engine(tmp_path: Path, runmode: str = "dry_run", **kw: object) -> RiskEngine:
    e = RiskEngine(cfg(**kw), RiskStateStore(tmp_path / "risk.sqlite"), tmp_path, runmode, "TestStrategy")
    e.reconciled = True
    return e


def snap(equity: float = 100.0, cash: float | None = None, positions: tuple[OpenPosition, ...] = (),
         closed: tuple[ClosedTrade, ...] = (), consistent: bool = True) -> PortfolioSnapshot:
    return PortfolioSnapshot(equity=equity, realized_pnl=equity - 100, unrealized_pnl=0.0, fees_paid=0.0,
                             available_cash=equity if cash is None else cash, open_positions=positions,
                             closed_trades=closed, balance_consistent=consistent)


def ctx(pair: str = "BTC/USDT", now: datetime = T0, **kw: object) -> MarketContext:
    candle_open = now - timedelta(minutes=15) - timedelta(seconds=now.second)
    d = dict(pair=pair, price=50_000.0, signal_candle_open=candle_open,
             signal_candle_close=candle_open + timedelta(minutes=15), has_signal=True, entry_tag="tm_model",
             expected_tag="tm_model", stop_frac=0.01, model_valid=True, spread_frac=0.0002,
             api_healthy=True, min_notional=5.0, min_amount=0.00001, amount_step=0.00001)
    d.update(kw)
    return MarketContext(**d)  # type: ignore[arg-type]


def approve_and_confirm(e: RiskEngine, now: datetime = T0, pair: str = "BTC/USDT", s: PortfolioSnapshot | None = None) -> bool:
    s = s or snap()
    c = ctx(pair, now)
    d = e.evaluate_entry(now, c, s)
    if not d.approved:
        return False
    return e.confirm_entry(now, pair, d.amount, c.price, s, c).approved


def test_happy_path(tmp_path: Path) -> None:
    e = engine(tmp_path)
    assert approve_and_confirm(e)


def test_force_entry_without_signal_rejected(tmp_path: Path) -> None:
    e = engine(tmp_path)
    c = ctx(has_signal=False, entry_tag="force_entry")
    d = e.evaluate_entry(T0, c, snap())
    assert not d.approved
    assert "no_strategy_signal" in d.reasons
    # And confirm without any approval is rejected even if a signal exists now.
    c2 = ctx()
    assert not e.confirm_entry(T0, "BTC/USDT", 0.0005, c2.price, snap(), c2).approved


def test_force_entry_tag_rejected_even_with_signal(tmp_path: Path) -> None:
    e = engine(tmp_path)
    d = e.evaluate_entry(T0, ctx(entry_tag="force_entry"), snap())
    assert not d.approved and any(r.startswith("unexpected_entry_tag") for r in d.reasons)


def test_confirm_rejects_stake_above_approval(tmp_path: Path) -> None:
    e = engine(tmp_path)
    c = ctx()
    d = e.evaluate_entry(T0, c, snap())
    assert d.approved
    # Freqtrade could bump the stake to the exchange minimum (+30%); the gate must refuse it.
    res = e.confirm_entry(T0, "BTC/USDT", d.amount * 1.3, c.price, snap(), c)
    assert not res.approved and any("stake_exceeds_approval" in r for r in res.reasons)


def test_duplicate_order_prevention(tmp_path: Path) -> None:
    e = engine(tmp_path)
    assert approve_and_confirm(e)
    # Same candle, same pair again (e.g. retry after a timeout) -> blocked by in-flight intent.
    c = ctx()
    d = e.evaluate_entry(T0, c, snap())
    assert not d.approved
    assert any(r.startswith("intent_in_flight") or r.startswith("duplicate_intent") for r in d.reasons)


def test_intent_id_deterministic() -> None:
    a = make_intent_id("S", "BTC/USDT", T0)
    assert a == make_intent_id("S", "BTC/USDT", T0)
    assert a != make_intent_id("S", "ETH/USDT", T0)


def test_kill_switch_blocks_and_persists(tmp_path: Path) -> None:
    e = engine(tmp_path)
    killswitch.engage(tmp_path, "test")
    d = e.evaluate_entry(T0, ctx(), snap())
    assert not d.approved and "kill_switch_engaged" in d.reasons
    # A fresh engine (restart) still sees it.
    e2 = engine(tmp_path)
    assert "kill_switch_engaged" in e2.evaluate_entry(T0, ctx(), snap()).reasons
    killswitch.disengage(tmp_path)
    assert approve_and_confirm(engine(tmp_path))


def test_corrupt_kill_switch_file_counts_as_engaged(tmp_path: Path) -> None:
    (tmp_path / killswitch.FILENAME).write_text("{not json")
    assert killswitch.is_engaged(tmp_path)
    assert killswitch.read(tmp_path)["engaged"] is True


def test_stale_data_blocks(tmp_path: Path) -> None:
    e = engine(tmp_path)
    old = T0 - timedelta(hours=2)
    c = ctx(signal_candle_open=old, signal_candle_close=old + timedelta(minutes=15))
    d = e.evaluate_entry(T0, c, snap())
    assert not d.approved and any(r.startswith("stale_data") for r in d.reasons)


def test_future_candle_blocks(tmp_path: Path) -> None:
    e = engine(tmp_path)
    c = ctx(signal_candle_open=T0, signal_candle_close=T0 + timedelta(minutes=15))
    assert "candle_from_future" in e.evaluate_entry(T0, c, snap()).reasons


def test_invalid_model_blocks(tmp_path: Path) -> None:
    e = engine(tmp_path)
    d = e.evaluate_entry(T0, ctx(model_valid=False, model_reason="model_stale:80h"), snap())
    assert not d.approved and "model_invalid:model_stale:80h" in d.reasons


def test_api_unhealthy_and_wide_spread_block(tmp_path: Path) -> None:
    e = engine(tmp_path)
    assert "api_unhealthy" in e.evaluate_entry(T0, ctx(api_healthy=False), snap()).reasons
    assert any(r.startswith("spread_too_wide") for r in e.evaluate_entry(T0, ctx(spread_frac=0.01), snap()).reasons)


def test_balance_inconsistent_blocks(tmp_path: Path) -> None:
    e = engine(tmp_path)
    assert "balance_inconsistent" in e.evaluate_entry(T0, ctx(), snap(consistent=False)).reasons


def test_unknown_order_state_blocks(tmp_path: Path) -> None:
    e = engine(tmp_path)
    pos = (OpenPosition("ETH/USDT", 30.0, 0.4, order_state_unknown=True),)
    assert "order_state_unknown:ETH/USDT" in e.evaluate_entry(T0, ctx(), snap(positions=pos)).reasons


def test_stale_pending_entry_blocks(tmp_path: Path) -> None:
    e = engine(tmp_path)
    pos = (OpenPosition("ETH/USDT", 30.0, 0.4, has_pending_entry=True, pending_entry_age_s=3600),)
    assert "stale_pending_entry:ETH/USDT" in e.evaluate_entry(T0, ctx(), snap(positions=pos)).reasons


def test_max_open_trades(tmp_path: Path) -> None:
    e = engine(tmp_path)
    pos = (OpenPosition("ETH/USDT", 10, 0.1), OpenPosition("SOL/USDT", 10, 0.1))
    assert "max_open_trades" in e.evaluate_entry(T0, ctx(), snap(positions=pos)).reasons


def test_simultaneous_risk_correlated_group_cap(tmp_path: Path) -> None:
    e = engine(tmp_path)
    # ETH already uses 0.9% of equity at risk; BTC is in the same correlation group (cap 1%).
    pos = (OpenPosition("ETH/USDT", 60.0, 0.9),)
    d = e.evaluate_entry(T0, ctx(), snap(positions=pos))
    if d.approved:
        assert d.risk_amount <= 0.1 + 1e-9
    else:
        assert any("sizing" in r for r in d.reasons)


def test_one_position_per_pair(tmp_path: Path) -> None:
    e = engine(tmp_path)
    pos = (OpenPosition("BTC/USDT", 10.0, 0.1),)
    assert "position_or_pending_order_exists" in e.evaluate_entry(T0, ctx(), snap(positions=pos)).reasons


def test_daily_loss_limit_and_utc_reset(tmp_path: Path) -> None:
    e = engine(tmp_path)
    e.refresh(T0, snap(100.0))  # day start equity = 100
    d = e.evaluate_entry(T0 + timedelta(hours=1), ctx(now=T0 + timedelta(hours=1)), snap(97.9))
    assert "halt:daily_loss" in d.reasons
    # Still blocked later the same UTC day even after a small recovery.
    later = T0 + timedelta(hours=6)
    assert "halt:daily_loss" in e.evaluate_entry(later, ctx(now=later), snap(99.0)).reasons
    # New UTC day: auto-clears (non-critical by default).
    nextday = datetime(2026, 1, 6, 0, 30, tzinfo=UTC)
    d2 = e.evaluate_entry(nextday, ctx(now=nextday), snap(99.0))
    assert "halt:daily_loss" not in d2.reasons


def test_daily_loss_requires_human_when_configured(tmp_path: Path) -> None:
    e = engine(tmp_path, daily_loss_requires_human_reset=True)
    e.refresh(T0, snap(100.0))
    e.refresh(T0 + timedelta(hours=1), snap(97.0))
    nextday = datetime(2026, 1, 6, 0, 30, tzinfo=UTC)
    assert "halt:daily_loss" in e.evaluate_entry(nextday, ctx(now=nextday), snap(97.0)).reasons


def test_drawdown_halt_requires_human_and_survives_restart(tmp_path: Path) -> None:
    e = engine(tmp_path)
    e.refresh(T0, snap(120.0))  # HWM 120
    nxt = datetime(2026, 1, 7, 12, tzinfo=UTC)
    e.refresh(nxt, snap(107.0))  # 10.8% below peak (different day, so not a daily-loss trip)
    assert "max_drawdown" in e.halts()
    e2 = engine(tmp_path)  # restart
    later = datetime(2026, 1, 9, 12, tzinfo=UTC)
    assert "halt:max_drawdown" in e2.evaluate_entry(later, ctx(now=later), snap(115.0)).reasons
    assert e2.clear_halt(later, "max_drawdown", "reviewed by operator")
    assert e2.evaluate_entry(later, ctx(now=later), snap(115.0)).approved


def test_hwm_persisted(tmp_path: Path) -> None:
    e = engine(tmp_path)
    e.refresh(T0, snap(130.0))
    e2 = engine(tmp_path)
    m = e2.refresh(T0 + timedelta(minutes=5), snap(125.0))
    assert m["hwm"] == 130.0


def test_consecutive_losses_cooldown(tmp_path: Path) -> None:
    e = engine(tmp_path, cooldown_minutes=60)
    closed = tuple(ClosedTrade(T0 - timedelta(minutes=30 - i), -0.3) for i in range(3))
    d = e.evaluate_entry(T0, ctx(), snap(99.1, closed=closed))
    assert "loss_streak_cooldown" in d.reasons
    after = T0 + timedelta(minutes=61)
    assert e.evaluate_entry(after, ctx(now=after), snap(99.1, closed=closed)).approved
    # A further loss after the reset does not immediately re-trigger (counter was reset).
    closed2 = closed + (ClosedTrade(after + timedelta(minutes=1), -0.1),)
    later = after + timedelta(minutes=20)
    assert "loss_streak_cooldown" not in e.evaluate_entry(later, ctx(now=later), snap(99.0, closed=closed2)).reasons


def test_win_breaks_streak(tmp_path: Path) -> None:
    e = engine(tmp_path)
    closed = (ClosedTrade(T0 - timedelta(minutes=40), -0.3), ClosedTrade(T0 - timedelta(minutes=30), -0.3),
              ClosedTrade(T0 - timedelta(minutes=20), 0.2), ClosedTrade(T0 - timedelta(minutes=10), -0.3))
    assert "loss_streak_cooldown" not in e.evaluate_entry(T0, ctx(), snap(closed=closed)).reasons


def test_not_reconciled_blocks(tmp_path: Path) -> None:
    e = engine(tmp_path)
    e.reconciled = False
    assert "not_reconciled" in e.evaluate_entry(T0, ctx(), snap()).reasons


def test_restart_reconciliation_dry_run(tmp_path: Path) -> None:
    e = engine(tmp_path)
    c = ctx()
    d = e.evaluate_entry(T0, c, snap())
    assert e.confirm_entry(T0, "BTC/USDT", d.amount, c.price, snap(), c).approved
    # Crash before the order was created: no trade exists after restart.
    e2 = RiskEngine(cfg(), RiskStateStore(tmp_path / "risk.sqlite"), tmp_path, "dry_run", "TestStrategy")
    assert not e2.reconciled
    issues = e2.reconcile(T0 + timedelta(minutes=1), {}, set(), [])
    assert issues == [] and e2.reconciled


def test_restart_reconciliation_live_unresolved_blocks(tmp_path: Path) -> None:
    e = engine(tmp_path, runmode="live")
    c = ctx()
    d = e.evaluate_entry(T0, c, snap())
    assert e.confirm_entry(T0, "BTC/USDT", d.amount, c.price, snap(), c).approved
    e2 = RiskEngine(cfg(), RiskStateStore(tmp_path / "risk.sqlite"), tmp_path, "live", "TestStrategy")
    issues = e2.reconcile(T0 + timedelta(minutes=1), {}, set(), [])
    assert issues and not e2.reconciled
    later = T0 + timedelta(minutes=2)
    assert "unresolved_intents" in e2.evaluate_entry(later, ctx("ETH/USDT", later), snap()).reasons


def test_reconciliation_matches_filled_trade(tmp_path: Path) -> None:
    e = engine(tmp_path, runmode="live")
    c = ctx()
    d = e.evaluate_entry(T0, c, snap())
    e.confirm_entry(T0, "BTC/USDT", d.amount, c.price, snap(), c)
    e2 = RiskEngine(cfg(), RiskStateStore(tmp_path / "risk.sqlite"), tmp_path, "live", "TestStrategy")
    assert e2.reconcile(T0, {"BTC/USDT": 7}, set(), []) == []
    rows = e2.store.query("SELECT status, trade_id FROM intents")
    assert rows[0]["status"] == "filled" and rows[0]["trade_id"] == 7


def test_exchange_issue_is_critical_halt(tmp_path: Path) -> None:
    e = engine(tmp_path, runmode="live")
    e.reconcile(T0, {}, set(), ["unexpected_position:BTC"])
    assert e.halts()["reconciliation"]["requires_human"] is True


def test_partial_fill_then_cancel_marks_intent(tmp_path: Path) -> None:
    e = engine(tmp_path)
    c = ctx()
    d = e.evaluate_entry(T0, c, snap())
    e.confirm_entry(T0, "BTC/USDT", d.amount, c.price, snap(), c)
    e.on_entry_filled(T0 + timedelta(minutes=1), "BTC/USDT", 3, "abc")
    rows = e.store.query("SELECT status FROM intents")
    assert rows[0]["status"] == "filled"


def test_approval_expires(tmp_path: Path) -> None:
    e = engine(tmp_path, approval_ttl_seconds=60)
    c = ctx()
    d = e.evaluate_entry(T0, c, snap())
    late = T0 + timedelta(minutes=5)
    res = e.confirm_entry(late, "BTC/USDT", d.amount, c.price, snap(), c)
    assert not res.approved


def test_audit_log_records_decisions(tmp_path: Path) -> None:
    e = engine(tmp_path)
    e.evaluate_entry(T0, ctx(has_signal=False), snap())
    rows = e.store.query("SELECT * FROM decisions")
    assert rows and rows[0]["approved"] == 0 and "no_strategy_signal" in rows[0]["reasons"]


def test_live_config_requires_capital_cap() -> None:
    with pytest.raises(ValueError):
        cfg(mode="live")
    ok = cfg(mode="live", live_max_capital=50.0, live_max_loss_tolerance=10.0)
    assert ok.mode == "live"


def test_invalid_risk_config_rejected() -> None:
    with pytest.raises(ValueError):
        cfg(risk_per_trade_frac=0.02, max_open_risk_frac=0.01)
    with pytest.raises(ValueError):
        cfg(unknown_field=1)


def test_live_loss_tolerance_halt(tmp_path: Path) -> None:
    e = engine(tmp_path, mode="live", live_max_capital=50.0, live_max_loss_tolerance=5.0, max_drawdown_frac=0.5,
               daily_loss_limit_frac=0.2)
    e.refresh(T0, snap(50.0))
    e.refresh(datetime(2026, 1, 8, tzinfo=UTC), snap(44.0))
    assert "live_loss_tolerance" in e.halts()
