"""Dry-run/live code paths of the real strategy callbacks (no exchange, no network).

Uses Freqtrade's real persistence (in-memory SQLite) and the real on-disk TradeMind risk store.
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pandas as pd
import pytest
from freqtrade.enums import CandleType, RunMode
from freqtrade.persistence import Order, Trade, init_db
from freqtrade.persistence.usedb_context import enable_database_use
from ft_fixtures import MARKETS, ROOT

from trademind.risk import killswitch
from trademind.risk.state import RiskStateStore

sys.path.insert(0, str(ROOT / "user_data" / "strategies"))
from EmaBaselineStrategy import EmaBaselineStrategy  # noqa: E402

pytestmark = pytest.mark.freqtrade
NOW = datetime(2026, 1, 5, 12, 0, 5, tzinfo=UTC)
PRICE = 50_000.0


class FakeDP:
    def __init__(self, df: pd.DataFrame, runmode: RunMode = RunMode.DRY_RUN) -> None:
        self.runmode = runmode
        self.df = df
        self._exchange = None
        self.orderbook_ok = True
        self.fail_df = False

    def get_analyzed_dataframe(self, pair: str, timeframe: str) -> tuple[pd.DataFrame, datetime]:
        if self.fail_df:
            raise RuntimeError("data provider failure")
        return self.df, NOW

    def market(self, pair: str) -> dict[str, Any]:
        return MARKETS[pair]

    def orderbook(self, pair: str, maximum: int) -> dict[str, Any]:
        if not self.orderbook_ok:
            raise ConnectionError("exchange API down")
        return {"bids": [[PRICE * 0.99995, 1.0]], "asks": [[PRICE * 1.00005, 1.0]]}

    def current_whitelist(self) -> list[str]:
        return ["BTC/USDT", "ETH/USDT"]


class FakeWallets:
    def get_starting_balance(self) -> float:
        return 100.0

    def get_free(self, currency: str) -> float:
        return 100.0

    def get_all_balances(self) -> dict[str, Any]:
        return {}


def analyzed(signal: bool = True, candle_open: datetime | None = None) -> pd.DataFrame:
    co = candle_open or (NOW.replace(second=0) - timedelta(minutes=15))
    return pd.DataFrame({
        "date": [pd.Timestamp(co)], "open": [PRICE], "high": [PRICE * 1.001], "low": [PRICE * 0.999],
        "close": [PRICE], "volume": [10.0], "enter_long": [1 if signal else 0],
        "enter_tag": ["tm_ema" if signal else None], "tm_stop_frac": [0.01], "tm_atr_pct": [0.005], "tm_vol_ok": [True],
    })


@pytest.fixture(autouse=True)
def _db() -> Any:
    enable_database_use()  # backtest tests in the same process switch Freqtrade to in-memory trades
    init_db("sqlite://")
    yield
    Trade.session.remove() if hasattr(Trade.session, "remove") else None


def make(tmp_path: Path, signal: bool = True, runmode: RunMode = RunMode.DRY_RUN, mode: str = "paper",
         dry_run: bool = True, risk: dict | None = None, reconcile: bool = True) -> EmaBaselineStrategy:
    cfg = json.loads((ROOT / "config.paper.json").read_text())
    cfg["freqai"]["enabled"] = False
    cfg["dry_run"] = dry_run
    cfg["candle_type_def"] = CandleType.SPOT  # normally injected by Freqtrade config processing
    cfg["trademind"].update(mode=mode, state_dir=str(tmp_path / "state"), notifications=False)
    rc = json.loads((ROOT / "config" / "risk.example.json").read_text())
    rc.update(risk or {})
    (tmp_path / "risk.json").write_text(json.dumps(rc))
    cfg["trademind"]["risk_config"] = str(tmp_path / "risk.json")
    s = EmaBaselineStrategy(cfg)
    s.dp = FakeDP(analyzed(signal), runmode)
    s.wallets = FakeWallets()
    s.bot_start()
    if reconcile:
        s.bot_loop_start(current_time=NOW)
    return s


def stake(s: EmaBaselineStrategy, tag: str | None = "tm_ema") -> float:
    return s.custom_stake_amount(pair="BTC/USDT", current_time=NOW, current_rate=PRICE, proposed_stake=99.0,
                                 min_stake=5.5, max_stake=99.0, leverage=1.0, entry_tag=tag, side="long")


def confirm(s: EmaBaselineStrategy, amount: float, tag: str | None = "tm_ema") -> bool:
    return s.confirm_trade_entry(pair="BTC/USDT", order_type="market", amount=amount, rate=PRICE,
                                 time_in_force="GTC", current_time=NOW, entry_tag=tag, side="long")


def test_signal_path_is_sized_confirmed_and_audited(tmp_path: Path) -> None:
    s = make(tmp_path)
    st = stake(s)
    assert 0 < st <= 0.5 / (0.01 + 0.003) + 1e-9
    assert confirm(s, st / PRICE)
    store = RiskStateStore(tmp_path / "state" / "risk_state.sqlite", read_only=True)
    rows = store.query("SELECT stage, approved FROM decisions ORDER BY id")
    assert [(r["stage"], r["approved"]) for r in rows][-2:] == [("evaluate", 1), ("confirm", 1)]
    assert store.get("heartbeat")["mode"] == "dry_run"
    store.close()


@pytest.mark.parametrize("signal,tag", [(False, "force_entry"), (False, "tm_ema"), (True, "force_entry")])
def test_force_entry_api_path_is_rejected(tmp_path: Path, signal: bool, tag: str) -> None:
    s = make(tmp_path, signal=signal)
    assert stake(s, tag) == 0.0
    assert confirm(s, 0.0005, tag) is False


def test_stake_rounded_up_by_freqtrade_is_rejected(tmp_path: Path) -> None:
    s = make(tmp_path)
    st = stake(s)
    assert confirm(s, st * 1.3 / PRICE) is False  # Freqtrade may bump up to +30% to meet minimums


def test_min_stake_above_risk_cap_skips(tmp_path: Path) -> None:
    s = make(tmp_path)
    got = s.custom_stake_amount(pair="BTC/USDT", current_time=NOW, current_rate=PRICE, proposed_stake=99.0,
                                min_stake=60.0, max_stake=99.0, leverage=1.0, entry_tag="tm_ema", side="long")
    assert got == 0.0


def test_internal_errors_fail_closed(tmp_path: Path) -> None:
    s = make(tmp_path)
    s.dp.fail_df = True
    assert stake(s) == 0.0
    assert confirm(s, 0.0005) is False


def test_unreconciled_start_blocks_entries(tmp_path: Path) -> None:
    s = make(tmp_path, reconcile=False)
    assert stake(s) == 0.0


def test_api_unhealthy_blocks(tmp_path: Path) -> None:
    s = make(tmp_path)
    s.dp.orderbook_ok = False
    assert stake(s) == 0.0


def test_stale_candle_blocks(tmp_path: Path) -> None:
    s = make(tmp_path)
    s.dp.df = analyzed(candle_open=NOW - timedelta(hours=3))
    assert stake(s) == 0.0


def test_kill_switch_blocks_and_cancels_pending_entries(tmp_path: Path) -> None:
    s = make(tmp_path)
    killswitch.engage(tmp_path / "state", "drill")
    assert stake(s) == 0.0
    assert s.check_entry_timeout(pair="BTC/USDT", trade=None, order=None, current_time=NOW) is True
    killswitch.disengage(tmp_path / "state")
    assert s.check_entry_timeout(pair="BTC/USDT", trade=None, order=None, current_time=NOW) is False


def test_live_runmode_without_activation_cannot_enter(tmp_path: Path) -> None:
    s = make(tmp_path, runmode=RunMode.LIVE, mode="live", dry_run=False,
             risk={"mode": "live", "live_max_capital": 50.0, "live_max_loss_tolerance": 10.0})
    assert any("live activation" in b for b in s._process_blocks)
    assert stake(s) == 0.0 and confirm(s, 0.0005) is False


def test_paper_bot_with_live_settings_is_blocked(tmp_path: Path) -> None:
    s = make(tmp_path, mode="live")
    assert s._process_blocks and stake(s) == 0.0


def test_risk_halt_survives_restart(tmp_path: Path) -> None:
    s = make(tmp_path)
    s.risk.halt(NOW, "max_drawdown", "drill", requires_human=True)
    s2 = make(tmp_path)  # restart
    assert stake(s2) == 0.0
    rows = s2.risk.store.query("SELECT reasons FROM decisions ORDER BY id DESC LIMIT 1")
    assert "halt:max_drawdown" in rows[0]["reasons"]


def _trade_with_entry(filled: bool) -> tuple[Trade, Order]:
    t = Trade(pair="BTC/USDT", stake_amount=38.0, amount=0.00076 if filled else 0.0, open_rate=PRICE,
              open_date=NOW, fee_open=0.001, fee_close=0.001, exchange="binance", is_open=True, leverage=1.0,
              base_currency="BTC", stake_currency="USDT", amount_requested=0.00076)
    o = Order(ft_order_side="buy", ft_pair="BTC/USDT", ft_is_open=not filled, ft_amount=0.00076, ft_price=PRICE,
              order_id="o-1", status="closed" if filled else "open", side="buy", order_type="market",
              amount=0.00076, filled=0.00076 if filled else 0.0, price=PRICE, average=PRICE,
              order_date=NOW, order_filled_date=NOW if filled else None)
    t.orders.append(o)
    Trade.session.add(t)
    Trade.commit()
    return t, o


def test_order_filled_links_intent_and_stores_stop(tmp_path: Path) -> None:
    s = make(tmp_path)
    st = stake(s)
    assert confirm(s, st / PRICE)
    t, o = _trade_with_entry(filled=True)
    s.order_filled(pair="BTC/USDT", trade=t, order=o, current_time=NOW)
    assert t.get_custom_data("tm_stop_frac") == pytest.approx(0.01)
    rows = s.risk.store.query("SELECT status, trade_id FROM intents")
    assert rows[-1]["status"] == "filled" and rows[-1]["trade_id"] == t.id
    # With the position open, a second entry on the same pair is refused (one position per pair).
    assert stake(s) == 0.0


def test_pending_entry_counts_toward_exposure_and_limits(tmp_path: Path) -> None:
    s = make(tmp_path)
    _trade_with_entry(filled=False)
    snap = s._snapshot(NOW + timedelta(minutes=1))
    assert snap.open_positions[0].has_pending_entry and snap.open_positions[0].stake == 38.0
    s.dp.df = analyzed()
    assert stake(s) == 0.0  # BTC already has a (pending) position


def test_restart_reconciliation_resolves_dry_run_intents(tmp_path: Path) -> None:
    s = make(tmp_path)
    st = stake(s)
    assert confirm(s, st / PRICE)  # crash after confirm, before any order existed
    s2 = make(tmp_path, reconcile=False)
    assert not s2.risk.reconciled
    s2.bot_loop_start(current_time=NOW + timedelta(minutes=1))
    assert s2.risk.reconciled
    statuses = {r["status"] for r in s2.risk.store.query("SELECT status FROM intents")}
    assert "submitted" not in statuses


def _fake_trade(minutes_open: int, stop: float = 0.01) -> SimpleNamespace:
    return SimpleNamespace(open_rate=100.0, open_date_utc=NOW - timedelta(minutes=minutes_open), is_short=False,
                           leverage=1.0, get_custom_data=lambda key, default=None: stop if key == "tm_stop_frac" else default)


def test_exit_rules(tmp_path: Path) -> None:
    s = make(tmp_path)
    ce = s.custom_exit
    assert ce(pair="BTC/USDT", trade=_fake_trade(30), current_time=NOW, current_rate=98.9, current_profit=-0.013) == "stop_gap_exit"
    assert ce(pair="BTC/USDT", trade=_fake_trade(30), current_time=NOW, current_rate=101.7, current_profit=0.016) == "take_profit"
    assert ce(pair="BTC/USDT", trade=_fake_trade(8 * 15), current_time=NOW, current_rate=100.2, current_profit=0.0) == "time_limit"
    assert ce(pair="BTC/USDT", trade=_fake_trade(30), current_time=NOW, current_rate=100.2, current_profit=0.0) is None
    sl = s.custom_stoploss(pair="BTC/USDT", trade=_fake_trade(30), current_time=NOW, current_rate=100.0,
                           current_profit=0.0, after_fill=True)
    assert sl == pytest.approx(0.01, abs=1e-6)


def test_signal_audit_is_persisted(tmp_path: Path) -> None:
    s = make(tmp_path)
    s.record_signal(analyzed(), "BTC/USDT", None)
    rows = s.risk.store.query("SELECT pair, signal FROM signals")
    assert rows == [{"pair": "BTC/USDT", "signal": 1}]


class FakeExchangeAPI:
    def __init__(self, orders: dict[str, list[dict[str, Any]]] | None = None, fail: bool = False) -> None:
        self.orders = orders or {}
        self.fail = fail

    def fetch_open_orders(self, pair: str) -> list[dict[str, Any]]:
        if self.fail:
            raise ConnectionError("timeout")
        return self.orders.get(pair, [])


class LiveWallets(FakeWallets):
    def __init__(self, balances: dict[str, float]) -> None:
        self.balances = balances

    def update(self) -> None:
        pass

    def get_all_balances(self) -> dict[str, Any]:
        return {k: SimpleNamespace(total=v) for k, v in self.balances.items()}


def _live_reconciler(tmp_path: Path, api: FakeExchangeAPI, balances: dict[str, float]) -> EmaBaselineStrategy:
    s = make(tmp_path, reconcile=False)
    s.tm_runmode = "live"
    s.dp._exchange = SimpleNamespace(_api=api, precisionMode=4)
    s.wallets = LiveWallets(balances)
    return s


def test_live_reconciliation_detects_unknown_orders(tmp_path: Path) -> None:
    s = _live_reconciler(tmp_path, FakeExchangeAPI({"BTC/USDT": [{"id": "not-in-db"}]}), {})
    issues = s._exchange_reconciliation([])
    assert "unknown_open_order:BTC/USDT:not-in-db" in issues


def test_live_reconciliation_detects_unexpected_position(tmp_path: Path) -> None:
    s = _live_reconciler(tmp_path, FakeExchangeAPI(), {"BTC": 0.01})  # ~500 USDT not owned by any trade
    assert any(i.startswith("unexpected_position:BTC") for i in s._exchange_reconciliation([]))
    s2 = _live_reconciler(tmp_path, FakeExchangeAPI(), {"BTC": 0.00000001})  # dust is ignored
    assert s2._exchange_reconciliation([]) == []


def test_live_reconciliation_fails_closed_when_exchange_unreachable(tmp_path: Path) -> None:
    s = _live_reconciler(tmp_path, FakeExchangeAPI(fail=True), {})
    issues = s._exchange_reconciliation([])
    assert any(i.startswith("cannot_verify_open_orders") for i in issues)
    s.risk.reconcile(NOW, {}, set(), issues)
    assert not s.risk.reconciled and "reconciliation" in s.risk.halts()
    assert stake(s) == 0.0


@pytest.mark.parametrize("runmode", [RunMode.DRY_RUN, RunMode.LIVE])
def test_analysis_wrappers_refuse_trading_runmodes(tmp_path: Path, runmode: RunMode) -> None:
    sys.path.insert(0, str(ROOT / "user_data" / "strategies_analysis"))
    from AnalysisWrappers import EmaBaselineSignalsOnly

    cfg = json.loads((ROOT / "config.paper.json").read_text())
    cfg["candle_type_def"] = CandleType.SPOT
    cfg["trademind"].update(state_dir=str(tmp_path / "state"), notifications=False)
    s = EmaBaselineSignalsOnly(cfg)
    s.dp = FakeDP(analyzed(), runmode)
    s.wallets = FakeWallets()
    with pytest.raises(RuntimeError, match="never run in dry-run or live"):
        s.bot_start()
    # And production strategy paths never contain the wrappers.
    assert not list((ROOT / "user_data" / "strategies").glob("AnalysisWrappers*"))


def test_shadow_only_bot_never_enters(tmp_path: Path) -> None:
    cfg_extra = {"shadow_only": True}
    s = make(tmp_path)
    s.tm_cfg.update(cfg_extra)
    s._process_blocks = []
    s._self_check()
    assert any("shadow_only" in b for b in s._process_blocks)
    assert stake(s) == 0.0 and confirm(s, 0.0005) is False


def test_exchange_connectivity_loss_is_recorded_once(tmp_path: Path) -> None:
    s = make(tmp_path)
    s.dp.orderbook_ok = False
    stake(s)
    stake(s)
    s.dp.orderbook_ok = True
    stake(s)
    kinds = [r["kind"] for r in s.risk.store.query("SELECT kind FROM events ORDER BY id")]
    assert kinds.count("exchange_connectivity") == 1 and "exchange_connectivity_restored" in kinds


@pytest.mark.parametrize("current_rate,current_profit", [(102.0, 0.017), (100.0, -0.003), (99.5, -0.008), (110.0, 0.097)])
def test_stop_price_is_exactly_entry_times_one_minus_stop(tmp_path: Path, current_rate: float, current_profit: float) -> None:
    """V3 parity fix: the stop must sit at open*(1-stop_frac) regardless of fee-inclusive current_profit.
    stoploss_from_open() with fee-inclusive profit placed stops ~2 fees (~30 bp) too tight."""
    s = make(tmp_path)
    t = _fake_trade(30, stop=0.01)
    sl = s.custom_stoploss(pair="BTC/USDT", trade=t, current_time=NOW, current_rate=current_rate,
                           current_profit=current_profit, after_fill=False)
    implied_stop_price = current_rate * (1 - sl)
    assert implied_stop_price == pytest.approx(99.0, abs=1e-9)


def test_price_already_through_stop_exits_immediately(tmp_path: Path) -> None:
    s = make(tmp_path)
    t = _fake_trade(30, stop=0.01)
    assert s.custom_stoploss(pair="BTC/USDT", trade=t, current_time=NOW, current_rate=97.0, current_profit=-0.033,
                             after_fill=False) == 0  # stop at current price
    assert s.custom_exit(pair="BTC/USDT", trade=t, current_time=NOW, current_rate=97.0, current_profit=-0.033) == "stop_gap_exit"
