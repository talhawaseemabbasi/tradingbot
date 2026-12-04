"""Features must be causal: values at row t never change when future rows are appended or altered."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from conftest import make_ohlcv

from trademind import features as F


def _all_features(df: pd.DataFrame) -> pd.DataFrame:
    parts = [F.basic_features(df)] + [F.period_features(df, p).add_suffix(f"_{p}") for p in (14, 48)]
    return pd.concat(parts, axis=1)


def test_features_unchanged_by_future_rows() -> None:
    full = make_ohlcv(1500, seed=1)
    cut = 1000
    past = _all_features(full.iloc[:cut].copy())
    with_future = _all_features(full).iloc[:cut]
    pd.testing.assert_frame_equal(past, with_future, check_exact=False, rtol=1e-12, atol=1e-12)


def test_features_unchanged_when_future_is_perturbed() -> None:
    a = make_ohlcv(1200, seed=2)
    b = a.copy()
    b.loc[900:, ["open", "high", "low", "close"]] *= 1.5  # shock the future
    b.loc[900:, "volume"] *= 10
    fa, fb = _all_features(a).iloc[:900], _all_features(b).iloc[:900]
    pd.testing.assert_frame_equal(fa, fb, check_exact=False, rtol=1e-12, atol=1e-12)


def test_label_alignment_uses_next_open_and_horizon_close() -> None:
    df = make_ohlcv(50, seed=3)
    h = 4
    y = F.forward_log_return(df, h)
    for t in (0, 10, 30):
        expected = np.log(df["close"].iloc[t + h] / df["open"].iloc[t + 1])
        assert y.iloc[t] == pytest.approx(expected)
    assert y.iloc[-h:].isna().all()  # unknown outcomes are never fabricated
    assert y.iloc[: len(df) - h].notna().all()


def test_label_is_the_only_forward_looking_column() -> None:
    df = make_ohlcv(400, seed=4)
    feats = _all_features(df)
    label = F.forward_log_return(df, 4)
    # Correlation of each feature with the *future* label should be tiny on random-walk data;
    # a leaked future price would show up as a near-perfect correlation.
    corr = feats.apply(lambda c: c.corr(label)).abs()
    assert corr.max() < 0.5


def test_label_rejects_invalid_horizon() -> None:
    with pytest.raises(ValueError):
        F.forward_log_return(make_ohlcv(10), 0)


def test_rsi_and_atr_ranges() -> None:
    df = make_ohlcv(500, seed=5)
    r = F.rsi(df["close"], 14).dropna()
    assert ((r >= 0) & (r <= 100)).all()
    assert (F.atr(df, 14).dropna() > 0).all()


def test_higher_timeframe_merge_is_causal() -> None:
    """Freqtrade's merge_informative_pair (used by FreqAI include_timeframes and @informative) must
    expose a 1h candle only once it has closed."""
    from freqtrade.strategy import merge_informative_pair

    base = make_ohlcv(400, start="2024-01-01", tf_minutes=15, seed=6)
    hourly = make_ohlcv(100, start="2024-01-01", tf_minutes=60, seed=7)
    hourly["marker"] = np.arange(len(hourly), dtype=float)  # value of the 1h candle starting at date
    merged = merge_informative_pair(base, hourly[["date", "marker", "close"]], "15m", "1h", ffill=True)
    for _, row in merged.dropna(subset=["marker_1h"]).iterrows():
        h_start = hourly["date"].iloc[int(row["marker_1h"])]
        # The 1h candle [h_start, h_start+1h) is known at its close; the 15m row's decision time is its close.
        assert h_start + pd.Timedelta(hours=1) <= row["date"] + pd.Timedelta(minutes=15)
    # And it is used as early as possible (no extra lag): 10:45 row sees the 10:00 1h candle.
    row = merged[merged["date"] == pd.Timestamp("2024-01-01 10:45", tz="UTC")].iloc[0]
    assert hourly["date"].iloc[int(row["marker_1h"])] == pd.Timestamp("2024-01-01 10:00", tz="UTC")
