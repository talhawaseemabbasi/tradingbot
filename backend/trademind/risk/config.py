"""Risk configuration: loaded from JSON, strictly validated, fail-closed on any problem."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class CostModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fee_frac_per_side: float = Field(0.001, ge=0, le=0.05)
    spread_frac_half: float = Field(0.0002, ge=0, le=0.05)
    slippage_frac_per_side: float = Field(0.0003, ge=0, le=0.05)

    @property
    def per_side(self) -> float:
        return self.fee_frac_per_side + self.spread_frac_half + self.slippage_frac_per_side

    @property
    def round_trip(self) -> float:
        return 2.0 * self.per_side


class RiskConfig(BaseModel):
    """Illustrative PAPER research limits. They are hypotheses, not guaranteed maximum losses:
    stops can gap, fill late, or fail, and losses can exceed these numbers."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["paper", "live"] = "paper"
    risk_per_trade_frac: float = Field(0.005, gt=0, le=0.02)
    max_open_risk_frac: float = Field(0.01, gt=0, le=0.05)
    daily_loss_limit_frac: float = Field(0.02, gt=0, le=0.2)
    max_drawdown_frac: float = Field(0.10, gt=0, le=0.5)
    max_open_trades: int = Field(2, ge=1, le=10)
    consecutive_loss_limit: int = Field(3, ge=1, le=50)
    cooldown_minutes: int = Field(1440, ge=0, le=60 * 24 * 30)
    max_trade_exposure_frac: float = Field(0.5, gt=0, le=1.0)
    max_portfolio_exposure_frac: float = Field(1.0, gt=0, le=1.0)
    fee_reserve_frac: float = Field(0.01, ge=0, le=0.2)
    min_stop_frac: float = Field(0.004, gt=0, lt=0.5)
    max_stop_frac: float = Field(0.03, gt=0, lt=0.5)
    correlation_groups: dict[str, list[str]] = Field(default_factory=dict)
    max_group_open_risk_frac: dict[str, float] = Field(default_factory=dict)
    costs: CostModel = Field(default_factory=lambda: CostModel())
    max_candle_delay_seconds: int = Field(600, ge=30, le=86400)
    max_model_age_hours: float = Field(72, gt=0, le=24 * 30)
    max_spread_frac: float = Field(0.002, gt=0, le=0.05)
    max_entry_order_age_minutes: int = Field(30, ge=1, le=24 * 60)
    approval_ttl_seconds: int = Field(900, ge=30, le=86400)
    stake_tolerance_frac: float = Field(0.02, ge=0, le=0.1)
    balance_tolerance_frac: float = Field(0.01, ge=0, le=0.1)
    allow_force_entry: bool = False
    daily_loss_requires_human_reset: bool = False
    # Live-only: operator-selected hard cap on capital the bot may treat as equity.
    live_max_capital: float | None = Field(None, gt=0)
    live_max_loss_tolerance: float | None = Field(None, gt=0)

    @model_validator(mode="after")
    def _check(self) -> RiskConfig:
        if self.min_stop_frac >= self.max_stop_frac:
            raise ValueError("min_stop_frac must be < max_stop_frac")
        if self.risk_per_trade_frac > self.max_open_risk_frac:
            raise ValueError("risk_per_trade_frac must be <= max_open_risk_frac")
        for group, cap in self.max_group_open_risk_frac.items():
            if group not in self.correlation_groups:
                raise ValueError(f"max_group_open_risk_frac references unknown group {group!r}")
            if not 0 < cap <= self.max_open_risk_frac:
                raise ValueError(f"group cap for {group!r} must be in (0, max_open_risk_frac]")
        seen: dict[str, str] = {}
        for group, pairs in self.correlation_groups.items():
            for p in pairs:
                if p in seen:
                    raise ValueError(f"pair {p} in multiple correlation groups")
                seen[p] = group
        if self.mode == "live":
            if self.live_max_capital is None or self.live_max_loss_tolerance is None:
                raise ValueError(
                    "live mode requires live_max_capital and live_max_loss_tolerance"
                )
            if self.live_max_loss_tolerance > self.live_max_capital:
                raise ValueError("live_max_loss_tolerance cannot exceed live_max_capital")
        return self

    def group_of(self, pair: str) -> str:
        for group, pairs in self.correlation_groups.items():
            if pair in pairs:
                return group
        # Ungrouped pairs are treated as their own group; aggregate cap still applies.
        return f"__single__:{pair}"


def load_risk_config(path: str | Path) -> RiskConfig:
    p = Path(path)
    raw = json.loads(p.read_text())
    raw = {k: v for k, v in raw.items() if not k.startswith("_")}
    return RiskConfig.model_validate(raw)
