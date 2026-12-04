"""Deterministic position sizing.

Position size = risk budget / (fractional stop distance + estimated round-trip costs),
then capped by available cash (after a fee reserve), per-trade exposure, portfolio exposure,
and rounded DOWN to the exchange lot step. If the exchange minimum would require a larger
position than the risk-approved cap, the trade is skipped (never rounded up).

All functions are pure and unit-tested; no I/O.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field


@dataclass(frozen=True)
class SizingInputs:
    equity: float  # mark-to-market equity in stake currency, net of fees
    available_cash: float  # free stake currency
    price: float  # expected entry price
    stop_frac: float  # fractional distance to stop, e.g. 0.01 = 1%
    cost_frac: float  # estimated round-trip costs (fees + spread + slippage), e.g. 0.003
    risk_per_trade_frac: float  # e.g. 0.005 = 0.5% of equity
    open_risk: float  # risk already at stake in open trades (stake currency)
    max_open_risk_frac: float  # e.g. 0.01 = 1% of equity aggregate
    open_exposure: float  # stake currency currently deployed in open trades
    max_portfolio_exposure_frac: float  # e.g. 1.0 = 100% of equity (no leverage)
    max_trade_exposure_frac: float  # per-trade notional cap as fraction of equity
    fee_reserve_frac: float  # fraction of available cash held back for fees
    min_notional: float | None = None  # exchange minimum cost (stake currency)
    min_amount: float | None = None  # exchange minimum amount (base currency)
    amount_step: float | None = None  # exchange lot step (base currency)


@dataclass(frozen=True)
class SizingResult:
    approved: bool
    stake: float  # stake currency notional after all caps and rounding
    amount: float  # base currency amount after rounding down
    risk_amount: float  # expected loss at stop including costs (stake currency)
    reasons: tuple[str, ...] = field(default_factory=tuple)
    caps: dict[str, float] = field(default_factory=dict)


def round_down_to_step(amount: float, step: float | None) -> float:
    """Round an amount down to the exchange lot step. Never rounds up."""
    if step is None or step <= 0:
        return amount
    # Use integer arithmetic on the step count to avoid float drift producing a value above amount.
    steps = math.floor(amount / step + 1e-12)
    rounded = steps * step
    # Guard against floating point representation pushing us above the input.
    if rounded > amount:
        rounded = (steps - 1) * step
    # Trim float noise (e.g. 0.30000000000000004) to the step's decimals, rounding down.
    decimals = max(0, -int(math.floor(math.log10(step)))) if step < 1 else 0
    factor = 10**decimals
    return math.floor(rounded * factor + 1e-9) / factor


def compute_position_size(inp: SizingInputs) -> SizingResult:
    reasons: list[str] = []

    numeric = {
        "equity": inp.equity,
        "available_cash": inp.available_cash,
        "price": inp.price,
        "stop_frac": inp.stop_frac,
        "cost_frac": inp.cost_frac,
    }
    for name, value in numeric.items():
        if value is None or not math.isfinite(value):
            return SizingResult(False, 0.0, 0.0, 0.0, (f"invalid_{name}",))
    if inp.equity <= 0:
        return SizingResult(False, 0.0, 0.0, 0.0, ("non_positive_equity",))
    if inp.price <= 0:
        return SizingResult(False, 0.0, 0.0, 0.0, ("non_positive_price",))
    if inp.stop_frac <= 0 or inp.stop_frac >= 1:
        return SizingResult(False, 0.0, 0.0, 0.0, ("invalid_stop_distance",))
    if inp.cost_frac < 0:
        return SizingResult(False, 0.0, 0.0, 0.0, ("negative_costs",))

    loss_frac = inp.stop_frac + inp.cost_frac  # loss per unit notional if the stop fills as planned

    risk_budget = inp.equity * inp.risk_per_trade_frac
    remaining_open_risk = inp.equity * inp.max_open_risk_frac - inp.open_risk
    risk_allowed = min(risk_budget, remaining_open_risk)
    if risk_allowed <= 0:
        return SizingResult(False, 0.0, 0.0, 0.0, ("aggregate_open_risk_limit",))

    caps = {
        "risk": risk_allowed / loss_frac,
        "cash": max(0.0, inp.available_cash * (1.0 - inp.fee_reserve_frac)),
        "trade_exposure": inp.equity * inp.max_trade_exposure_frac,
        "portfolio_exposure": max(
            0.0, inp.equity * inp.max_portfolio_exposure_frac - inp.open_exposure
        ),
    }
    stake = min(caps.values())
    binding = min(caps, key=lambda k: caps[k])
    if stake <= 0:
        return SizingResult(False, 0.0, 0.0, 0.0, (f"{binding}_cap_zero",), caps)

    amount = round_down_to_step(stake / inp.price, inp.amount_step)
    stake = amount * inp.price

    if amount <= 0:
        reasons.append("amount_rounds_to_zero")
    if inp.min_amount is not None and amount < inp.min_amount:
        reasons.append("below_exchange_min_amount")
    if inp.min_notional is not None and stake < inp.min_notional:
        reasons.append("below_exchange_min_notional")

    risk_amount = stake * loss_frac
    if reasons:
        # Skip rather than round up: the minimum order would breach the risk-approved cap.
        return SizingResult(False, 0.0, 0.0, 0.0, tuple(reasons), caps)
    return SizingResult(True, stake, amount, risk_amount, (f"binding_cap={binding}",), caps)
