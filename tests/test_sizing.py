from __future__ import annotations

import math

import pytest

from trademind.risk.sizing import SizingInputs, compute_position_size, round_down_to_step


def base(**kw: object) -> SizingInputs:
    d = dict(
        equity=100.0, available_cash=100.0, price=50_000.0, stop_frac=0.01, cost_frac=0.003,
        risk_per_trade_frac=0.005, open_risk=0.0, max_open_risk_frac=0.01, open_exposure=0.0,
        max_portfolio_exposure_frac=1.0, max_trade_exposure_frac=0.5, fee_reserve_frac=0.01,
        min_notional=5.0, min_amount=0.00001, amount_step=0.00001,
    )
    d.update(kw)
    return SizingInputs(**d)  # type: ignore[arg-type]


def test_risk_based_size_formula() -> None:
    r = compute_position_size(base())
    # risk budget 0.50 / (0.01 + 0.003) = 38.46 -> rounded down to lot step
    assert r.approved
    assert r.stake <= 0.5 / 0.013 + 1e-9
    assert r.stake >= 0.5 / 0.013 - 50_000 * 0.00001  # within one lot step below the ideal size
    assert r.risk_amount <= 0.5 + 1e-9


def test_rounding_never_rounds_up() -> None:
    for amount in [0.123456789, 1.0, 0.3, 2.99999999, 0.00001]:
        for step in [0.00001, 0.001, 0.1, 1.0, 0.5]:
            out = round_down_to_step(amount, step)
            assert out <= amount + 1e-15
            assert out >= amount - step - 1e-9
            assert math.isclose(round(out / step), out / step, abs_tol=1e-6)


def test_min_notional_skip_instead_of_round_up() -> None:
    # Wide stop -> tiny risk-based stake below exchange minimum -> must skip, not bump to minimum.
    r = compute_position_size(base(stop_frac=0.2, equity=10.0, available_cash=10.0))
    assert not r.approved
    assert "below_exchange_min_notional" in r.reasons
    assert r.stake == 0.0


def test_min_amount_skip() -> None:
    r = compute_position_size(base(min_amount=1.0, min_notional=None))
    assert not r.approved
    assert "below_exchange_min_amount" in r.reasons


def test_capped_by_available_cash_with_fee_reserve() -> None:
    r = compute_position_size(base(available_cash=20.0))
    assert r.approved
    assert r.stake <= 20.0 * 0.99 + 1e-9
    assert r.reasons == ("binding_cap=cash",)


def test_capped_by_trade_exposure() -> None:
    r = compute_position_size(base(stop_frac=0.004, cost_frac=0.0))
    assert r.stake <= 50.0 + 1e-9  # 50% of equity per trade


def test_aggregate_open_risk_limit_blocks() -> None:
    r = compute_position_size(base(open_risk=1.0))  # already 1% of 100 at risk
    assert not r.approved
    assert "aggregate_open_risk_limit" in r.reasons


def test_aggregate_open_risk_partially_used_shrinks_size() -> None:
    full = compute_position_size(base())
    partial = compute_position_size(base(open_risk=0.8))  # only 0.20 left of 1.00
    assert partial.approved and partial.risk_amount <= 0.2 + 1e-9
    assert partial.stake < full.stake


def test_portfolio_exposure_cap() -> None:
    r = compute_position_size(base(open_exposure=95.0))
    assert r.stake <= 5.0 + 1e-9 or not r.approved


@pytest.mark.parametrize("field,value", [("equity", 0.0), ("price", 0.0), ("stop_frac", 0.0),
                                         ("stop_frac", 1.5), ("equity", float("nan")), ("cost_frac", -1.0)])
def test_invalid_inputs_fail_closed(field: str, value: float) -> None:
    r = compute_position_size(base(**{field: value}))
    assert not r.approved and r.stake == 0.0


def test_fee_costs_shrink_position() -> None:
    cheap = compute_position_size(base(cost_frac=0.0))
    pricey = compute_position_size(base(cost_frac=0.01))
    assert pricey.stake < cheap.stake
