"""Decision engine, strategy registry (fail closed) and the V2 production strategy end to end (offline)."""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from conftest import make_ohlcv
from ft_fixtures import ROOT, backtest_config, offline_exchange, write_data

from trademind.decision import decide, load_registry
from trademind.research import features_v2 as FV
from trademind.research.strategies_v2 import FAMILIES, grid, signals

sys.path.insert(0, str(ROOT / "user_data" / "strategies"))
NOW = datetime(2026, 1, 5, 12, tzinfo=UTC)
CFG_A = {"ema": [20, 50], "adx_min": 20, "stop_atr": 2.0}


def _decide(**kw):  # type: ignore[no-untyped-def]
    base = dict(global_blocks=[], in_position=False, position_strategy=None, approved_signals={}, shadow_signals={},
                regime="bull", approved_ids=[])
    base.update(kw)
    return decide("BTC/USDT", NOW, **base)


def test_no_approved_strategy_means_hold_cash() -> None:
    d = _decide(shadow_signals={"s1": {"entry": True}})
    assert d.action == "HOLD" and "no_validated_strategy" in d.reasons[0] and d.shadow_signals == ["s1"]


def test_risk_blocks_suspend_even_with_signal() -> None:
    d = _decide(global_blocks=["kill_switch_engaged"], approved_ids=["a"], approved_signals={"a": {"entry": True}})
    assert d.action == "SUSPEND" and d.reasons == ["risk:kill_switch_engaged"]


def test_buy_requires_signal_and_allowed_regime() -> None:
    sig = {"a": {"entry": True, "allowed_regimes": ["bull"]}}
    assert _decide(approved_ids=["a"], approved_signals=sig).action == "BUY"
    assert _decide(approved_ids=["a"], approved_signals=sig, regime="bear").action == "HOLD"
    assert _decide(approved_ids=["a"], approved_signals={"a": {"entry": False}}).action == "HOLD"


def test_sell_only_on_own_strategy_exit() -> None:
    assert _decide(in_position=True, position_strategy="a", approved_signals={"a": {"exit": True}}).action == "SELL"
    assert _decide(in_position=True, position_strategy="a", approved_signals={"a": {"exit": False}}).action == "HOLD"


def _registry(tmp: Path, status: str = "DEV_PASS", stale: bool = False, params: dict | None = None,
              approved: bool = True) -> tuple[Path, Path]:
    gates = tmp / "gates.json"
    gates.write_text(json.dumps({"candidates": {"A_trend@15m": {"status": status}}}))
    sha = hashlib.sha256(gates.read_bytes()).hexdigest()
    reg = tmp / "approved.json"
    entry = {"id": "a15", "family": "A_trend", "tf": "15m", "params": params or CFG_A, "mode": "paper",
             "research_candidate": "A_trend@15m", "gates_sha256": "0" * 64 if stale else sha}
    if approved:
        entry.update(approved_by="owner", approved_at="2026-12-04")
    reg.write_text(json.dumps({"strategies": [entry, {"id": "sh", "family": "C_breakout", "tf": "1h", "mode": "shadow",
                                                      "params": {"n": 20, "vz_min": 0.5, "stop_atr": 2.0}}]}))
    return reg, gates


def test_registry_valid_approval_loads(tmp_path: Path) -> None:
    reg, gates = _registry(tmp_path)
    ok, problems = load_registry(reg, gates, "paper")
    assert [s.id for s in ok] == ["a15"] and problems == []
    sh, _ = load_registry(reg, gates, "shadow")
    assert [s.id for s in sh] == ["sh"]


@pytest.mark.parametrize("kw,needle", [({"status": "FAIL"}, "not passing"), ({"stale": True}, "stale approval"),
                                       ({"approved": False}, "missing owner approval"),
                                       ({"params": {"ema": [5, 9], "adx_min": 20, "stop_atr": 2.0}}, "outside pre-registered grid")])
def test_registry_rejects_unvalidated_or_stale(tmp_path: Path, kw: dict, needle: str) -> None:
    reg, gates = _registry(tmp_path, **kw)
    ok, problems = load_registry(reg, gates, "paper")
    assert ok == [] and needle in problems[0]


def test_exit_rules_match_research_signals() -> None:
    from TradeMindV2Strategy import exit_rules

    ind = FV.indicators(make_ohlcv(600, seed=4))
    for fam in FAMILIES:
        for cfg in grid(fam):
            s = signals(cfg, ind, "15m")
            tp, hold = exit_rules(fam, cfg.p)
            assert (tp, hold) == (s.tp_r, s.hold), cfg.key


def test_merge_fires_once_per_signal_candle() -> None:
    from trademind.ft.v2_frames import merge_onto_base

    base = make_ohlcv(16, start="2024-01-01", tf_minutes=15)
    hourly = pd.DataFrame({"date": pd.date_range("2024-01-01", periods=4, freq="1h", tz="UTC")})
    cols = pd.DataFrame({"date": hourly["date"], "e_x": [True, False, True, True], "x_x": False,
                         "s_x": 0.01, "t_x": hourly["date"]})
    m = merge_onto_base(base, "15m", cols, "1h", "x")
    assert list(np.flatnonzero(m["e_x"].to_numpy())) == [3, 11, 15]  # once after each closed signal hour


def _run_v2_backtest(tmp: Path, registry: dict, gates: dict | None,  # type: ignore[type-arg]
                     extra_tm: dict | None = None) -> list:  # type: ignore[type-arg]
    from freqtrade.commands.optimize_commands import setup_optimize_configuration
    from freqtrade.enums import RunMode
    from freqtrade.optimize.backtesting import Backtesting

    write_data(tmp / "data")
    reg = tmp / "approved.json"
    reg.write_text(json.dumps(registry))
    gp = tmp / "gates.json"
    if gates is not None:
        gp.write_text(json.dumps(gates))
        for e in registry["strategies"]:
            e.setdefault("gates_sha256", hashlib.sha256(gp.read_bytes()).hexdigest())
        reg.write_text(json.dumps(registry))
    args = backtest_config(tmp, "TradeMindV2Strategy", "20240401-20240520", freqai=False,
                           extra_tm={"strategy_registry": str(reg), "research_gates": str(gp), **(extra_tm or {})})
    with offline_exchange():
        config = setup_optimize_configuration(args, RunMode.BACKTEST)
        bt = Backtesting(config)
        bt.start()
    return bt.results["strategy"]["TradeMindV2Strategy"]["trades"]


@pytest.mark.freqtrade
def test_v2_strategy_holds_cash_without_approval(tmp_path: Path) -> None:
    trades = _run_v2_backtest(tmp_path, {"strategies": [{"id": "sh", "family": "A_trend", "tf": "15m", "mode": "shadow",
                                                         "params": CFG_A}]}, None)
    assert trades == []


@pytest.mark.freqtrade
def test_v2_strategy_trades_approved_strategy_through_risk_gate(tmp_path: Path) -> None:
    reg = {"strategies": [{"id": "a15", "family": "A_trend", "tf": "15m", "mode": "paper", "params": CFG_A,
                           "research_candidate": "A_trend@15m", "approved_by": "test", "approved_at": "2026-12-04"}]}
    trades = _run_v2_backtest(tmp_path, reg, {"candidates": {"A_trend@15m": {"status": "DEV_PASS"}}})
    assert trades, "approved strategy should trade on the synthetic trend fixture"
    for t in trades:
        assert t["enter_tag"] == "v2:a15"
        stop = 1 - t["stop_loss_abs"] / t["open_rate"]
        assert t["stake_amount"] * (stop + 0.003) <= 0.005 * 160 + 1e-6  # risk-sized (equity stays < 160 here)
