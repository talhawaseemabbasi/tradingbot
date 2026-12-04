"""V2 research engine: simulator execution rules, causality of features/regimes, walk-forward hygiene."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from conftest import make_ohlcv

from trademind.research import features_v2 as FV
from trademind.research.simulator import CostModel, outcomes, select_non_overlapping, sized_return
from trademind.research.strategies_v2 import FAMILIES, Signals, grid, signals

C0 = CostModel(per_side=0.0, stop_extra=0.0)


def sig(n: int, stop: float = 0.02, tp_r: float | None = 2.0, hold: int = 5, exit_at: list[int] | None = None) -> Signals:
    ex = np.zeros(n, dtype=bool)
    for i in exit_at or []:
        ex[i] = True
    return Signals(np.zeros(n, dtype=bool), ex, np.full(n, stop), tp_r, hold)


def bars(o, h, lo, c=None):  # type: ignore[no-untyped-def]
    o, h, lo = map(lambda x: np.asarray(x, dtype=float), (o, h, lo))
    return o, h, lo, (np.asarray(c, dtype=float) if c is not None else o.copy())


def test_entry_at_next_open_and_take_profit_at_target() -> None:
    o, h, lo, c = bars([100, 100, 101, 103, 104], [100, 101, 102, 105, 105], [100, 99.5, 100.5, 102, 103])
    out = outcomes(o, h, lo, c, sig(5, stop=0.02, tp_r=2.0), np.array([0]), C0)
    assert out.entry_px[0] == 100  # open of bar 1
    assert out.exit_px[0] == pytest.approx(104.0)  # target 100*(1+0.04) hit in bar 3, filled at target
    assert out.reason[0] == 2 and out.exit_bar[0] == 3


def test_stop_wins_when_bar_touches_both() -> None:
    o, h, lo, c = bars([100, 100, 100], [100, 110, 100], [100, 90, 100])
    out = outcomes(o, h, lo, c, sig(3, stop=0.02, tp_r=2.0), np.array([0]), C0)
    assert out.reason[0] == 1 and out.exit_px[0] == pytest.approx(98.0)


def test_gap_through_stop_fills_at_open() -> None:
    o, h, lo, c = bars([100, 100, 95, 96], [100, 100.5, 96, 97], [100, 99.5, 94, 95])
    out = outcomes(o, h, lo, c, sig(4, stop=0.02, tp_r=None), np.array([0]), C0)
    assert out.reason[0] == 0 and out.exit_px[0] == pytest.approx(95.0)  # worse than the 98 stop


def test_signal_exit_fills_next_open_and_time_exit() -> None:
    o, h, lo, c = bars([100, 100, 101, 102, 103, 104, 105, 106], [101] * 8, [99.5] * 8)
    h = np.maximum(h, o)
    out = outcomes(o, h, lo, c, sig(8, stop=0.02, tp_r=None, hold=10, exit_at=[2]), np.array([0]), C0)
    assert out.reason[0] == 3 and out.exit_px[0] == pytest.approx(102.0) and out.exit_bar[0] == 3
    out2 = outcomes(o, h, lo, c, sig(8, stop=0.02, tp_r=None, hold=3), np.array([0]), C0)
    assert out2.reason[0] == 4 and out2.exit_bar[0] == 4 and out2.exit_px[0] == pytest.approx(103.0)


def test_costs_charged_once_per_side_and_stop_slippage() -> None:
    o, h, lo, c = bars([100, 100, 100, 100], [100, 100, 100, 100], [100, 100, 100, 100])
    out = outcomes(o, h, lo, c, sig(4, stop=0.02, tp_r=None, hold=2), np.array([0]), CostModel(0.0015, 0.0005))
    assert out.ret_net[0] == pytest.approx(0.9985 / 1.0015 - 1)  # flat price -> exactly 2 sides of cost
    o2, h2, l2, c2 = bars([100, 100, 100], [100, 100, 100], [100, 97, 100])
    s = outcomes(o2, h2, l2, c2, sig(3, stop=0.02, tp_r=None), np.array([0]), CostModel(0.0015, 0.0005))
    assert s.exit_px[0] == pytest.approx(98 * 0.9995)


def test_latency_delays_entry() -> None:
    o, h, lo, c = bars([100, 101, 102, 103, 104], [105] * 5, [99] * 5)
    out = outcomes(o, h, lo, c, sig(5, tp_r=None, hold=1), np.array([0]), CostModel(0, 0, latency_bars=1))
    assert out.entry_bar[0] == 2 and out.entry_px[0] == 102


def test_non_overlapping_selection() -> None:
    n = 30
    o = np.full(n, 100.0)
    out = outcomes(o, o + 0.5, o - 0.5, o, sig(n, stop=0.02, tp_r=None, hold=5), np.array([0, 2, 7, 8, 20]), C0)
    take = select_non_overlapping(out)
    # first trade enters bar 1, flat after bar 6 -> signal at 2 (entry 3) skipped, signal at 7 (entry 8) taken
    assert list(out.signal_bar[take]) == [0, 7, 20]


def test_sized_return_caps_exposure() -> None:
    r = sized_return(np.array([0.01, 0.01]), np.array([0.001, 0.05]), 0.0015)
    assert r[0] == pytest.approx(0.5 * 0.01) and r[1] == pytest.approx(0.005 / 0.053 * 0.01)


def test_v2_features_and_indicators_are_causal() -> None:
    full = make_ohlcv(1200, seed=21)
    a = FV.feature_frame(FV.indicators(full.iloc[:900])).iloc[:900]
    b = FV.feature_frame(FV.indicators(full)).iloc[:900]
    pd.testing.assert_frame_equal(a, b, check_exact=False, rtol=1e-12, atol=1e-12)


def test_strategy_signals_are_causal() -> None:
    full = make_ohlcv(1500, seed=22)
    for fam in FAMILIES:
        for cfg in grid(fam)[:2]:
            s_short = signals(cfg, FV.indicators(full.iloc[:1000]), "15m")
            s_full = signals(cfg, FV.indicators(full), "15m")
            assert np.array_equal(s_short.entry[:1000], s_full.entry[:1000]), cfg.key
            assert np.allclose(s_short.stop[:1000], s_full.stop[:1000], equal_nan=True)


def test_causal_merge_waits_for_higher_timeframe_close() -> None:
    base = make_ohlcv(48, start="2024-01-01", tf_minutes=15)
    hourly = pd.DataFrame({"date": pd.date_range("2024-01-01", periods=12, freq="1h", tz="UTC"),
                           "x": np.arange(12, dtype=float)})
    m = FV.causal_merge(base, "15m", hourly, "1h", ["x"], "h_")
    # 15m candle 00:45 closes 01:00 = close of the 00:00 hourly candle -> sees x=0; 00:30 sees nothing.
    assert np.isnan(m.loc[2, "h_x"]) and m.loc[3, "h_x"] == 0 and m.loc[7, "h_x"] == 1


def test_grid_sizes_match_preregistered_budget() -> None:
    import json
    from pathlib import Path

    reg = json.loads((Path(__file__).resolve().parents[1] / "config" / "research_v2.json").read_text())
    fams = reg["budget"]["families"]
    assert len(grid("A_trend")) == 8 and len(grid("B_mean_reversion")) == 16
    assert len(grid("C_breakout")) == 8 and len(grid("D_momentum")) == 8 and len(grid("E_pullback")) == 8
    assert set(FAMILIES) <= set(fams)
