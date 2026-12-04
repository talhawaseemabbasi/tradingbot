from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from conftest import make_ohlcv

from trademind.data.quality import check_ohlcv, drop_incomplete_last_candle, parse_data_filename
from trademind.models.promotion import EvalMetrics, PromotionRules, decide, evaluate_predictions
from trademind.models.registry import ModelRegistry
from trademind.validation import metrics as M
from trademind.validation.gates import evaluate_gates
from trademind.validation.regimes import label_regimes
from trademind.validation.splits import HoldoutLock, purged_chronological_split, walk_forward_windows

NOW = datetime(2030, 1, 1, tzinfo=UTC)


# ---------------------------------------------------------------- splits / leakage
def test_purged_split_has_no_label_overlap() -> None:
    dates = pd.date_range("2024-01-01", periods=1000, freq="15min", tz="UTC")
    test_start = dates[700].to_pydatetime()
    h = 4
    s = purged_chronological_split(dates, test_start, label_horizon=h)
    assert s.purged == h
    last_train = s.train_idx.max()
    # The last training label resolves at row last_train + h, strictly before the first test row.
    assert last_train + h < s.test_idx.min()
    assert set(s.train_idx).isdisjoint(s.test_idx)


def test_walk_forward_windows_are_chronological_and_non_overlapping() -> None:
    wins = list(walk_forward_windows(datetime(2024, 1, 1, tzinfo=UTC), datetime(2024, 7, 1, tzinfo=UTC), 90, 7))
    assert wins
    for w in wins:
        assert w.train_end <= w.test_start and w.train_end - w.train_start == timedelta(days=90)
    for a, b in zip(wins, wins[1:], strict=False):
        assert a.test_end <= b.test_start


def test_holdout_lock_detects_tuning(tmp_path: Path) -> None:
    lock = HoldoutLock(tmp_path / "h.jsonl")
    lock.record("cfgA", "first")
    lock.record("cfgA", "rerun same config")
    assert not lock.is_contaminated()
    entry = lock.record("cfgB", "changed config")
    assert entry["contaminated"] and lock.is_contaminated()


# ---------------------------------------------------------------- data quality
def test_clean_data_passes() -> None:
    rep = check_ohlcv(make_ohlcv(500), "15m", now=NOW)
    assert rep.ok and rep.duplicates == 0 and rep.missing_candles == 0 and rep.misaligned == 0


def test_millisecond_resolution_timestamps_are_aligned() -> None:
    df = make_ohlcv(200)
    df["date"] = df["date"].astype("datetime64[ms, UTC]")  # pandas 3 / feather often use ms
    rep = check_ohlcv(df, "15m", now=NOW)
    assert rep.misaligned == 0 and rep.ok


def test_duplicates_gaps_misalignment_detected() -> None:
    df = make_ohlcv(300)
    dup = pd.concat([df, df.iloc[[10]]]).sort_values("date").reset_index(drop=True)
    assert check_ohlcv(dup, "15m", now=NOW).duplicates == 1
    gap = df.drop(index=range(100, 110)).reset_index(drop=True)
    rep = check_ohlcv(gap, "15m", now=NOW)
    assert rep.missing_candles == 10 and rep.ok  # gaps are warnings (real outages), not filled
    mis = df.copy()
    mis.loc[5, "date"] = mis.loc[5, "date"] + pd.Timedelta(minutes=1)
    assert check_ohlcv(mis, "15m", now=NOW).misaligned >= 1


def test_ohlc_violation_and_nan_detected() -> None:
    df = make_ohlcv(100)
    df.loc[3, "high"] = df.loc[3, "low"] * 0.5
    df.loc[4, "close"] = np.nan
    rep = check_ohlcv(df, "15m", now=NOW)
    assert not rep.ok and rep.ohlc_violations >= 1 and rep.nan_rows == 1


def test_incomplete_and_stale_candles() -> None:
    df = make_ohlcv(100, start="2030-01-01")
    last_open = df["date"].iloc[-1].to_pydatetime()
    rep = check_ohlcv(df, "15m", now=last_open + timedelta(minutes=5))
    assert rep.incomplete_last and not rep.ok
    trimmed = drop_incomplete_last_candle(df, "15m", last_open + timedelta(minutes=5))
    assert len(trimmed) == len(df) - 1
    stale = check_ohlcv(df, "15m", now=last_open + timedelta(days=2))
    assert any("stale" in w for w in stale.warnings)


def test_naive_timestamps_rejected() -> None:
    df = make_ohlcv(50)
    df["date"] = df["date"].dt.tz_localize(None)
    assert not check_ohlcv(df, "15m", now=NOW).ok


def test_parse_data_filename() -> None:
    assert parse_data_filename("BTC_USDT-15m.feather") == ("BTC/USDT", "15m")
    assert parse_data_filename("garbage.feather") is None


# ---------------------------------------------------------------- metrics
def _trades() -> pd.DataFrame:
    return pd.DataFrame({
        "pair": ["BTC/USDT"] * 4,
        "open_date": pd.to_datetime(["2024-01-01 00:00", "2024-01-02 00:00", "2024-01-03 00:00", "2024-01-04 00:00"], utc=True),
        "close_date": pd.to_datetime(["2024-01-01 02:00", "2024-01-02 02:00", "2024-01-03 02:00", "2024-01-04 02:00"], utc=True),
        "profit_abs": [1.0, -0.5, 2.0, -1.0], "profit_ratio": [0.02, -0.01, 0.04, -0.02],
        "stake_amount": [50.0] * 4, "amount": [1.0] * 4, "fees_abs": [0.15] * 4, "fee_open": [0.0015] * 4,
    })


def test_trade_stats() -> None:
    s = M.trade_stats(_trades())
    assert s.trades == 4 and s.wins == 2 and s.win_rate == 0.5
    assert s.profit_factor == pytest.approx(3.0 / 1.5)
    assert s.expectancy_abs == pytest.approx(0.375)
    assert s.fees_paid == pytest.approx(0.6)


def test_empty_trades_are_explicit() -> None:
    s = M.trade_stats(pd.DataFrame(columns=["profit_abs", "profit_ratio", "open_date", "close_date"]))
    assert s.trades == 0 and s.win_rate is None and s.profit_factor is None


def test_drawdown_sharpe_sortino() -> None:
    eq = pd.Series([100, 110, 99, 120], index=pd.date_range("2024-01-01", periods=4, freq="D", tz="UTC"), dtype=float)
    assert M.max_drawdown(eq) == pytest.approx(0.1)
    d = M.daily_returns(eq)
    assert M.sharpe(d) is not None and M.sortino(d) is not None
    assert M.sharpe(pd.Series([0.0, 0.0, 0.0])) is None


def test_exposure_merges_overlaps() -> None:
    t = pd.DataFrame({"open_date": pd.to_datetime(["2024-01-01 00:00", "2024-01-01 01:00"], utc=True),
                      "close_date": pd.to_datetime(["2024-01-01 02:00", "2024-01-01 03:00"], utc=True)})
    frac = M.exposure_fraction(t, pd.Timestamp("2024-01-01", tz="UTC"), pd.Timestamp("2024-01-01 06:00", tz="UTC"))
    assert frac == pytest.approx(0.5)


def test_mark_to_market_equity_books_realised_pnl() -> None:
    idx = pd.date_range("2024-01-01", periods=6, freq="1h", tz="UTC")
    closes = {"BTC/USDT": pd.Series([100, 101, 102, 103, 104, 105], index=idx, dtype=float)}
    t = pd.DataFrame({"pair": ["BTC/USDT"], "open_date": [idx[1]], "close_date": [idx[4]], "amount": [1.0],
                      "open_rate": [101.0], "stake_amount": [101.0], "profit_abs": [2.5], "fee_open": [0.0]})
    eq = M.mark_to_market_equity(t, closes, 1000.0, idx)
    assert eq.iloc[0] == 1000 and eq.iloc[2] == pytest.approx(1001.0) and eq.iloc[-1] == pytest.approx(1002.5)


def test_block_bootstrap_deterministic_and_insufficient() -> None:
    x = np.random.default_rng(0).normal(0.001, 0.01, 300)
    a = M.circular_block_bootstrap(x, np.mean, 10, n_boot=300)
    b = M.circular_block_bootstrap(x, np.mean, 10, n_boot=300)
    assert a == b and a[1] <= a[0] <= a[2]
    assert M.circular_block_bootstrap(x[:5], np.mean, 10) is None


def test_regimes_label_days() -> None:
    idx = pd.date_range("2024-01-01", periods=120, freq="D", tz="UTC")
    up = pd.Series(np.linspace(100, 200, 120), index=idx)
    labels = label_regimes(up)
    assert labels.iloc[-1] == "bull" and labels.iloc[0] == "unknown"


# ---------------------------------------------------------------- gates
GATES = {"min_oos_trades": 100, "min_profit_factor": 1.5, "max_drawdown": 0.10, "min_regimes_with_trades": 3,
         "min_trades_per_regime": 10, "min_regime_expectancy": -0.002}


def test_gates_inconclusive_with_too_few_trades() -> None:
    rep = evaluate_gates({"trades": 20, "expectancy_ratio": 0.01, "profit_factor": 3, "max_drawdown": 0.02,
                          "lookahead_findings": 0, "critical_test_failures": 0}, GATES)
    assert rep.overall == "INCONCLUSIVE"
    assert {r.name: r.status for r in rep.results}["sample_size"] == "INCONCLUSIVE"


def test_small_sample_with_clearly_negative_expectancy_fails() -> None:
    rep = evaluate_gates({"trades": 39, "expectancy_ratio": -0.003, "expectancy_ci_hi": -0.0015,
                          "profit_factor": 0.4, "max_drawdown": 0.04, "lookahead_findings": 0,
                          "critical_test_failures": 0}, GATES)
    assert rep.overall == "FAIL"
    assert {r.name: r.status for r in rep.results}["positive_net_expectancy"] == "FAIL"
    # ...but a small sample with an inconclusive CI stays INCONCLUSIVE, never PASS.
    rep2 = evaluate_gates({"trades": 39, "expectancy_ratio": 0.003, "expectancy_ci_hi": 0.01,
                           "profit_factor": 2.0, "max_drawdown": 0.04, "lookahead_findings": 0,
                           "critical_test_failures": 0}, GATES)
    assert rep2.overall == "INCONCLUSIVE"


def test_gates_fail_on_negative_expectancy() -> None:
    rep = evaluate_gates({"trades": 300, "expectancy_ratio": -0.001, "profit_factor": 0.8, "max_drawdown": 0.05,
                          "lookahead_findings": 0, "critical_test_failures": 0}, GATES)
    assert rep.overall == "FAIL"


def test_gates_pass_only_when_everything_passes() -> None:
    reg = {k: {"trades": 50, "expectancy_ratio": 0.002} for k in ("bull", "bear", "sideways")}
    good = {"trades": 300, "expectancy_ratio": 0.003, "expectancy_ci_lo": 0.001, "profit_factor": 1.8,
            "max_drawdown": 0.06, "stress_expectancy_ratio": 0.001, "regime_expectancy": reg,
            "lookahead_findings": 0, "critical_test_failures": 0, "holdout_contaminated": False}
    assert evaluate_gates(good, GATES).overall == "PASS"
    assert evaluate_gates({**good, "lookahead_findings": None}, GATES).overall == "INCONCLUSIVE"
    assert evaluate_gates({**good, "holdout_contaminated": True}, GATES).overall == "FAIL"
    assert evaluate_gates({**good, "stress_expectancy_ratio": -0.001}, GATES).overall == "FAIL"


# ---------------------------------------------------------------- promotion
def test_promotion_rules() -> None:
    rules = PromotionRules(min_eval_rows=50)
    rng = np.random.default_rng(0)
    y = rng.normal(0, 0.01, 600)
    good = evaluate_predictions(0.3 * y + rng.normal(0, 0.002, 600), y, rules.entry_threshold)
    noise = evaluate_predictions(rng.normal(0, 0.01, 600), y, rules.entry_threshold)
    assert decide(good, None, rules).promote
    assert not decide(noise, None, rules).promote
    assert not decide(good, EvalMetrics(600, 0.9, 0.001, 0.01, 0.01, 10, 0.01, True), rules).promote  # worse than incumbent
    nan_pred = evaluate_predictions(np.full(600, np.nan), y, rules.entry_threshold)
    assert not decide(nan_pred, None, rules).promote
    const = evaluate_predictions(np.zeros(600), y, rules.entry_threshold)
    assert "degenerate_predictions" in decide(const, None, rules).reasons


def test_registry_records_and_state(tmp_path: Path) -> None:
    reg = ModelRegistry(tmp_path)
    reg.record("BTC/USDT", "promoted", {"trained_ts": 1700000000, "candidate_metrics": {"ic": 0.05}})
    assert reg.approved_trained_ts("BTC/USDT") == 1700000000
    reg.record("BTC/USDT", "rejected", {"reasons": ["ic_below_min"]})
    assert reg.last_rejection("BTC/USDT") is not None
    assert reg.approved_trained_ts("BTC/USDT") == 1700000000  # rejection keeps the incumbent
    assert len(reg.history()) == 2
    (tmp_path / "trademind_promotion_state.json").write_text("{corrupt")
    assert reg.approved_trained_ts("BTC/USDT") is None  # corrupt state -> nothing approved (fail closed)
