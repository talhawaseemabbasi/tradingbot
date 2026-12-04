"""End-to-end with fixtures (no network): data -> features -> FreqAI prediction -> risk-gated paper
decision -> simulated order -> exit -> exported trades -> computed metrics."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import pytest
from ft_fixtures import ROOT, backtest_config, offline_exchange, write_data

pytestmark = pytest.mark.freqtrade
# Freqtrade names a stop "trailing_stop_loss" whenever custom_stoploss set it above the initial backstop;
# here that is the fixed per-trade ATR stop (stoploss_from_open), not a trailing stop.
ALLOWED_EXITS = {"stop_loss", "trailing_stop_loss", "stoploss_on_exchange", "take_profit", "time_limit",
                 "stop_gap_exit", "signal_invalidated", "ema_cross_down", "force_exit", "exit_signal"}


def run_backtest(args: dict) -> dict:
    from freqtrade.commands.optimize_commands import setup_optimize_configuration
    from freqtrade.enums import RunMode
    from freqtrade.optimize.backtesting import Backtesting

    with offline_exchange():
        config = setup_optimize_configuration(args, RunMode.BACKTEST)
        bt = Backtesting(config)
        bt.start()
        return bt.results


def check_risk_invariants(trades: pd.DataFrame, start_balance: float = 100.0) -> None:
    assert not trades.empty
    # Never more than max_open_trades (2) simultaneously.
    events = sorted([(t, 1) for t in trades["open_date"]] + [(t, -1) for t in trades["close_date"]],
                    key=lambda x: (x[0], x[1]))
    open_n = peak = 0
    for _, d in events:
        open_n += d
        peak = max(peak, open_n)
    assert peak <= 2
    # Per-trade risk at the stop (incl. modelled costs) never exceeds 0.5% of equity at entry (+1 lot of slack).
    for t in trades.sort_values("open_date").itertuples():
        # initial_stop_loss_ratio is the static backstop set at entry; the per-trade ATR stop that
        # sizing used is applied right after the fill (custom_stoploss, after_fill=True).
        assert abs(t.initial_stop_loss_ratio) <= 0.03 + 1e-9  # hard backstop = risk.max_stop_frac
        stop = 1 - t.stop_loss_abs / t.open_rate  # distance from entry (custom stop is fixed vs open)
        assert 0.004 - 1e-9 <= stop <= 0.03 + 1e-9  # within risk.min_stop_frac..max_stop_frac
        realized_before = trades[trades["close_date"] <= t.open_date]["profit_abs"].sum()
        eq = start_balance + realized_before  # realised equity at entry (open P&L adds small slack)
        assert t.stake_amount <= 0.5 * eq * 1.03  # per-trade exposure cap (50% of equity)
        assert t.stake_amount * (stop + 0.003) <= 0.005 * eq * 1.05 + 1e-6
    assert set(trades["exit_reason"]) <= ALLOWED_EXITS, set(trades["exit_reason"])


def test_ema_baseline_end_to_end(tmp_path: Path) -> None:
    write_data(tmp_path / "data")
    res = run_backtest(backtest_config(tmp_path, "EmaBaselineStrategy", "20240301-20240501", freqai=False))
    stats = res["strategy"]["EmaBaselineStrategy"]
    trades = pd.DataFrame(stats["trades"])
    for c in ("open_date", "close_date"):
        trades[c] = pd.to_datetime(trades[c], utc=True)
    check_risk_invariants(trades)
    assert set(trades["enter_tag"]) == {"tm_ema"}
    assert list((tmp_path / "results").glob("backtest-result-*.zip"))


def test_model_strategy_end_to_end_with_metrics(tmp_path: Path) -> None:
    write_data(tmp_path / "data")
    args = backtest_config(tmp_path, "TradeMindStrategy", "20240401-20240501", freqai=True)
    args["freqaimodel"] = "TradeMindLGBMRegressor"
    res = run_backtest(args)
    stats = res["strategy"]["TradeMindStrategy"]
    trades = pd.DataFrame(stats["trades"])
    for c in ("open_date", "close_date"):
        trades[c] = pd.to_datetime(trades[c], utc=True)
    check_risk_invariants(trades)
    assert set(trades["enter_tag"]) == {"tm_model"}

    # Model governance: every candidate is recorded with metadata; promoted ones were approved.
    reg = list((tmp_path / "ud" / "models" / "test-e2e").glob("trademind_registry.jsonl"))
    assert reg
    records = [json.loads(x) for x in reg[0].read_text().splitlines()]
    assert any(r["decision"] == "promoted" for r in records)
    for r in records:
        assert r["purged_rows"] >= 4 and r["fit_rows"] > 0 and r["versions"]["freqtrade"]
        assert r["eval_start"] < r["window_end"]

    # Exported results -> report metrics (persisted JSON-serialisable summary).
    sys.path.insert(0, str(ROOT / "scripts"))
    import report

    run_dir = tmp_path / "results"
    run_dir.mkdir(exist_ok=True)
    loaded = report.load_export(run_dir)
    assert loaded is not None and len(loaded["trades"]) == len(trades)
    from trademind.validation import metrics as M

    tstats = M.trade_stats(loaded["trades"])
    assert tstats.trades == len(trades) and tstats.fees_paid > 0
    (tmp_path / "metrics.json").write_text(json.dumps(tstats.to_dict()))
    assert json.loads((tmp_path / "metrics.json").read_text())["trades"] == len(trades)


def test_force_entry_style_entry_rejected_in_backtest_gate(tmp_path: Path) -> None:
    """A strategy whose dataframe has NO signal must never open trades even if Freqtrade is asked to
    size one: we call the real callbacks of a backtest-initialised strategy directly."""
    write_data(tmp_path / "data")
    from freqtrade.commands.optimize_commands import setup_optimize_configuration
    from freqtrade.enums import RunMode
    from freqtrade.optimize.backtesting import Backtesting

    args = backtest_config(tmp_path, "EmaBaselineStrategy", "20240301-20240310", freqai=False)
    with offline_exchange():
        config = setup_optimize_configuration(args, RunMode.BACKTEST)
        bt = Backtesting(config)
        strat = bt.strategylist[0]
        bt._set_strategy(strat)  # attaches dp/wallets and runs bot_start (backtest runmode)
        data, _ = bt.load_bt_data()
        processed = strat.advise_all_indicators(data)
        df = processed["BTC/USDT"].copy()
        df["enter_long"] = 0
        bt.dataprovider._set_cached_df("BTC/USDT", "15m", df, config["candle_type_def"])
        bt.dataprovider._set_dataframe_max_index("BTC/USDT", len(df))
        now = df["date"].iloc[-1].to_pydatetime() + pd.Timedelta(minutes=15)
        stake = strat.custom_stake_amount(pair="BTC/USDT", current_time=now, current_rate=float(df["close"].iloc[-1]),
                                          proposed_stake=50.0, min_stake=5.0, max_stake=100.0, leverage=1.0,
                                          entry_tag="force_entry", side="long")
        assert stake == 0.0
        ok = strat.confirm_trade_entry(pair="BTC/USDT", order_type="market", amount=0.001,
                                       rate=float(df["close"].iloc[-1]), time_in_force="GTC", current_time=now,
                                       entry_tag="force_entry", side="long")
        assert ok is False
