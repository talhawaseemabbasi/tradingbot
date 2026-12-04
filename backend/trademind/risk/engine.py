"""Deterministic, fail-closed risk engine.

The engine is pure decision logic over explicit inputs (a portfolio snapshot and a market
context) plus a persistent store. The Freqtrade strategy adapts Freqtrade objects into those
inputs and calls the engine from the *actual* entry path:

* ``custom_stake_amount``  -> :meth:`RiskEngine.evaluate_entry` (sizes and records an approval)
* ``confirm_trade_entry``  -> :meth:`RiskEngine.confirm_entry` (requires a matching approval)

Because every entry Freqtrade makes - signal, force-entry API, Telegram, UI - passes through
``confirm_trade_entry``, an entry without a fresh, sized approval for a real model signal is
rejected. Any exception inside the engine must be converted to a rejection by the caller.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from trademind.risk import killswitch
from trademind.risk.config import RiskConfig
from trademind.risk.sizing import SizingInputs, compute_position_size
from trademind.risk.state import (
    INTENT_APPROVED,
    INTENT_CANCELLED,
    INTENT_EXPIRED,
    INTENT_FILLED,
    INTENT_SUBMITTED,
    INTENT_UNRESOLVED,
    RiskStateStore,
    iso,
    parse_iso,
)

logger = logging.getLogger(__name__)

SEVERITY_INFO = "info"
SEVERITY_WARNING = "warning"
SEVERITY_CRITICAL = "critical"


@dataclass(frozen=True)
class OpenPosition:
    pair: str
    stake: float
    risk_amount: float
    has_pending_entry: bool = False
    pending_entry_age_s: float | None = None
    order_state_unknown: bool = False
    trade_id: int | None = None


@dataclass(frozen=True)
class ClosedTrade:
    close_time: datetime
    profit_abs: float  # net of fees


@dataclass(frozen=True)
class PortfolioSnapshot:
    equity: float
    realized_pnl: float
    unrealized_pnl: float
    fees_paid: float
    available_cash: float
    open_positions: tuple[OpenPosition, ...] = ()
    closed_trades: tuple[ClosedTrade, ...] = ()  # ascending by close_time
    balance_consistent: bool = True
    balance_detail: str = ""

    @property
    def open_exposure(self) -> float:
        return sum(p.stake for p in self.open_positions)


@dataclass(frozen=True)
class MarketContext:
    pair: str
    price: float
    signal_candle_open: datetime  # open time of the last *closed* candle
    signal_candle_close: datetime  # close time of that candle
    has_signal: bool  # strategy entry signal present on that candle
    entry_tag: str | None
    expected_tag: str
    stop_frac: float
    model_valid: bool
    model_reason: str = ""
    spread_frac: float | None = None  # None when unavailable (backtest) -> cost model used
    api_healthy: bool = True
    min_notional: float | None = None
    min_amount: float | None = None
    amount_step: float | None = None


@dataclass(frozen=True)
class RiskDecision:
    approved: bool
    reasons: tuple[str, ...]
    stake: float = 0.0
    amount: float = 0.0
    risk_amount: float = 0.0
    intent_id: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


def make_intent_id(strategy: str, pair: str, candle_open: datetime) -> str:
    """Deterministic: one intent per (strategy, pair, signal candle). Survives restarts."""
    raw = f"{strategy}|{pair}|{iso(candle_open)}"
    return hashlib.sha256(raw.encode()).hexdigest()[:24]


class RiskEngine:
    def __init__(
        self,
        config: RiskConfig,
        store: RiskStateStore,
        state_dir: str | Path,
        runmode: str,
        strategy_name: str,
        on_event: Callable[[str, str, str, dict[str, Any]], None] | None = None,
        audit: bool = True,
    ) -> None:
        self.cfg = config
        self.store = store
        self.state_dir = Path(state_dir)
        self.runmode = runmode  # "backtest", "dry_run" or "live"
        self.strategy_name = strategy_name
        self.on_event = on_event
        self.audit = audit
        self.reconciled = runmode == "backtest"  # live/dry must reconcile before first entry
        self._last_equity_sample: datetime | None = None

    # ------------------------------------------------------------------ events
    def _event(self, now: datetime, severity: str, kind: str, message: str, details: dict[str, Any] | None = None) -> None:
        details = details or {}
        self.store.log_event(now, severity, kind, message, details)
        log = logger.critical if severity == SEVERITY_CRITICAL else logger.warning
        log("[risk] %s: %s %s", kind, message, details)
        if self.on_event is not None:
            try:
                self.on_event(severity, kind, message, details)
            except Exception:  # notifications must never affect risk decisions
                logger.exception("risk event callback failed")

    # ------------------------------------------------------------------ halts
    def halts(self) -> dict[str, dict[str, Any]]:
        return self.store.get("halts", {}) or {}

    def halt(
        self, now: datetime, kind: str, message: str, requires_human: bool,
        severity: str = SEVERITY_CRITICAL, auto_clear_day: str | None = None,
    ) -> None:
        halts = self.halts()
        if kind in halts:
            return
        halts[kind] = {
            "message": message,
            "since": iso(now),
            "severity": severity,
            "requires_human": requires_human,
            "auto_clear_day": auto_clear_day,
        }
        self.store.set("halts", halts, now)
        self._event(now, severity, f"halt:{kind}", message, {"requires_human": requires_human})

    def clear_halt(self, now: datetime, kind: str, operator_note: str) -> bool:
        """Operator action (CLI). Never called automatically for human-review halts."""
        halts = self.halts()
        if kind not in halts:
            return False
        halts.pop(kind)
        self.store.set("halts", halts, now)
        if kind == "max_drawdown":
            # Operator accepted the drawdown: re-base the high-water mark to current equity.
            self.store.set("hwm_rebase_requested", True, now)
        self._event(now, SEVERITY_WARNING, f"halt_cleared:{kind}", operator_note)
        return True

    # ------------------------------------------------------------------ bookkeeping
    def refresh(self, now: datetime, snap: PortfolioSnapshot) -> dict[str, Any]:
        """Update HWM, UTC-day start equity, loss streaks; trip halts. Idempotent."""
        if now.tzinfo is None:
            raise ValueError("now must be timezone-aware UTC")
        now = now.astimezone(UTC)
        equity = snap.equity

        # High-water mark (persisted).
        hwm = self.store.get("hwm")
        if hwm is None or self.store.get("hwm_rebase_requested", False):
            hwm = equity
            self.store.set("hwm_rebase_requested", False, now)
        hwm = max(float(hwm), equity)
        self.store.set("hwm", hwm, now)
        drawdown = 0.0 if hwm <= 0 else max(0.0, (hwm - equity) / hwm)

        # UTC daily boundary.
        today = now.date().isoformat()
        if self.store.get("day") != today:
            self.store.set("day", today, now)
            self.store.set("day_start_equity", equity, now)
            halts = self.halts()
            dl = halts.get("daily_loss")
            if dl and not dl.get("requires_human") and dl.get("auto_clear_day") != today:
                halts.pop("daily_loss")
                self.store.set("halts", halts, now)
                self._event(now, SEVERITY_INFO, "halt_auto_cleared:daily_loss", "new UTC day")
        day_start = float(self.store.get("day_start_equity", equity))
        daily_loss = 0.0 if day_start <= 0 else max(0.0, (day_start - equity) / day_start)

        if daily_loss >= self.cfg.daily_loss_limit_frac:
            self.halt(
                now, "daily_loss",
                f"daily loss {daily_loss:.2%} >= limit {self.cfg.daily_loss_limit_frac:.2%}",
                requires_human=self.cfg.daily_loss_requires_human_reset,
                severity=SEVERITY_CRITICAL if self.cfg.daily_loss_requires_human_reset else SEVERITY_WARNING,
                auto_clear_day=today,
            )
        if drawdown >= self.cfg.max_drawdown_frac:
            self.halt(
                now, "max_drawdown",
                f"drawdown {drawdown:.2%} from peak {hwm:.2f} >= limit {self.cfg.max_drawdown_frac:.2%}",
                requires_human=True,
            )
        if self.cfg.mode == "live" and self.cfg.live_max_loss_tolerance is not None:
            start = self.store.get("live_start_equity")
            if start is None:
                self.store.set("live_start_equity", equity, now)
            elif float(start) - equity >= self.cfg.live_max_loss_tolerance:
                self.halt(now, "live_loss_tolerance",
                          f"live loss {float(start) - equity:.2f} >= operator tolerance", True)

        # Consecutive-loss cooldown, derived from persisted trade history (restart-safe).
        reset_at_raw = self.store.get("loss_counter_reset_at")
        reset_at = parse_iso(reset_at_raw) if reset_at_raw else None
        streak: list[ClosedTrade] = []
        for t in reversed(snap.closed_trades):
            if reset_at is not None and t.close_time <= reset_at:
                break
            if t.profit_abs < 0:
                streak.append(t)
            else:
                break
        if len(streak) >= self.cfg.consecutive_loss_limit:
            last = streak[0].close_time
            until = last + timedelta(minutes=self.cfg.cooldown_minutes)
            self.store.set("cooldown_until", iso(until), now)
            self.store.set("loss_counter_reset_at", iso(last), now)
            self._event(now, SEVERITY_WARNING, "cooldown",
                        f"{len(streak)} consecutive losses; entries paused until {iso(until)}")
            streak = []

        if self.runmode != "backtest" and (
            self._last_equity_sample is None or now - self._last_equity_sample >= timedelta(minutes=5)
        ):
            self.store.record_equity(now, equity, snap.realized_pnl, snap.unrealized_pnl,
                                     snap.fees_paid, hwm, drawdown)
            self._last_equity_sample = now

        return {
            "equity": equity,
            "hwm": hwm,
            "drawdown": drawdown,
            "day_start_equity": day_start,
            "daily_loss": daily_loss,
            "loss_streak": len(streak),
        }

    # ------------------------------------------------------------------ checks
    def global_block_reasons(self, now: datetime, snap: PortfolioSnapshot) -> list[str]:
        reasons: list[str] = []
        if killswitch.is_engaged(self.state_dir):
            reasons.append("kill_switch_engaged")
        for kind in sorted(self.halts()):
            reasons.append(f"halt:{kind}")
        cooldown = self.store.get("cooldown_until")
        if cooldown and now < parse_iso(cooldown):
            reasons.append("loss_streak_cooldown")
        if not self.reconciled:
            reasons.append("not_reconciled")
        if not snap.balance_consistent:
            reasons.append("balance_inconsistent")
        if snap.equity <= 0:
            reasons.append("non_positive_equity")
        for p in snap.open_positions:
            if p.order_state_unknown:
                reasons.append(f"order_state_unknown:{p.pair}")
            if (
                p.has_pending_entry
                and p.pending_entry_age_s is not None
                and p.pending_entry_age_s > self.cfg.max_entry_order_age_minutes * 60
            ):
                reasons.append(f"stale_pending_entry:{p.pair}")
        if self.store.intents(statuses=(INTENT_UNRESOLVED,)):
            reasons.append("unresolved_intents")
        if len(snap.open_positions) >= self.cfg.max_open_trades:
            reasons.append("max_open_trades")
        return reasons

    def _pair_block_reasons(self, now: datetime, ctx: MarketContext, snap: PortfolioSnapshot) -> list[str]:
        reasons: list[str] = []
        if not ctx.has_signal:
            reasons.append("no_strategy_signal")
        if ctx.entry_tag != ctx.expected_tag and not self.cfg.allow_force_entry:
            reasons.append(f"unexpected_entry_tag:{ctx.entry_tag}")
        candle_delay = (now - ctx.signal_candle_close).total_seconds()
        if candle_delay > self.cfg.max_candle_delay_seconds:
            reasons.append(f"stale_data:{int(candle_delay)}s")
        if candle_delay < -1:
            reasons.append("candle_from_future")  # clock skew or incomplete candle
        if not ctx.model_valid:
            reasons.append(f"model_invalid:{ctx.model_reason or 'unspecified'}")
        if not ctx.api_healthy:
            reasons.append("api_unhealthy")
        if ctx.spread_frac is not None and ctx.spread_frac > self.cfg.max_spread_frac:
            reasons.append(f"spread_too_wide:{ctx.spread_frac:.5f}")
        if not (self.cfg.min_stop_frac <= ctx.stop_frac <= self.cfg.max_stop_frac):
            reasons.append(f"stop_out_of_bounds:{ctx.stop_frac:.5f}")
        if any(p.pair == ctx.pair for p in snap.open_positions):
            reasons.append("position_or_pending_order_exists")
        for intent in self.store.intents(pair=ctx.pair, statuses=(INTENT_SUBMITTED, INTENT_UNRESOLVED)):
            reasons.append(f"intent_in_flight:{intent['intent_id']}")
        return reasons

    # ------------------------------------------------------------------ entry path
    def evaluate_entry(self, now: datetime, ctx: MarketContext, snap: PortfolioSnapshot) -> RiskDecision:
        self._expire_intents(now)
        metrics = self.refresh(now, snap)
        reasons = self.global_block_reasons(now, snap) + self._pair_block_reasons(now, ctx, snap)

        group = self.cfg.group_of(ctx.pair)
        group_open_risk = sum(
            p.risk_amount for p in snap.open_positions if self.cfg.group_of(p.pair) == group
        )
        total_open_risk = sum(p.risk_amount for p in snap.open_positions)
        remaining_total = snap.equity * self.cfg.max_open_risk_frac - total_open_risk
        group_cap = self.cfg.max_group_open_risk_frac.get(group, self.cfg.max_open_risk_frac)
        remaining_group = snap.equity * group_cap - group_open_risk
        remaining = min(remaining_total, remaining_group)
        effective_open_risk = snap.equity * self.cfg.max_open_risk_frac - remaining

        cost_frac = self.cfg.costs.round_trip
        if ctx.spread_frac is not None:
            # Use the observed spread if it is worse than the modelled one.
            cost_frac = max(cost_frac, 2 * (self.cfg.costs.fee_frac_per_side + self.cfg.costs.slippage_frac_per_side) + ctx.spread_frac)

        sizing = compute_position_size(
            SizingInputs(
                equity=snap.equity,
                available_cash=snap.available_cash,
                price=ctx.price,
                stop_frac=ctx.stop_frac,
                cost_frac=cost_frac,
                risk_per_trade_frac=self.cfg.risk_per_trade_frac,
                open_risk=effective_open_risk,
                max_open_risk_frac=self.cfg.max_open_risk_frac,
                open_exposure=snap.open_exposure,
                max_portfolio_exposure_frac=self.cfg.max_portfolio_exposure_frac,
                max_trade_exposure_frac=self.cfg.max_trade_exposure_frac,
                fee_reserve_frac=self.cfg.fee_reserve_frac,
                min_notional=ctx.min_notional,
                min_amount=ctx.min_amount,
                amount_step=ctx.amount_step,
            )
        )
        if not sizing.approved:
            reasons.extend(f"sizing:{r}" for r in sizing.reasons)

        details = {
            "price": ctx.price, "stop_frac": ctx.stop_frac, "cost_frac": cost_frac,
            "equity": snap.equity, "caps": sizing.caps, "group": group,
            "candle": iso(ctx.signal_candle_open), **metrics,
        }
        if reasons:
            decision = RiskDecision(False, tuple(reasons), details=details)
        else:
            intent_id = make_intent_id(self.strategy_name, ctx.pair, ctx.signal_candle_open)
            existing = self.store.get_intent(intent_id)
            if existing and existing["status"] not in (INTENT_APPROVED, INTENT_EXPIRED):
                decision = RiskDecision(False, (f"duplicate_intent:{existing['status']}",), details=details)
            else:
                self.store.upsert_intent(
                    intent_id=intent_id, pair=ctx.pair, candle_ts=iso(ctx.signal_candle_open),
                    created_at=iso(now),
                    expires_at=iso(now + timedelta(seconds=self.cfg.approval_ttl_seconds)),
                    status=INTENT_APPROVED, approved_stake=sizing.stake, approved_amount=sizing.amount,
                    risk_amount=sizing.risk_amount, stop_frac=ctx.stop_frac, trade_id=None,
                    order_id=None, updated_at=iso(now), note=None,
                )
                decision = RiskDecision(True, sizing.reasons, sizing.stake, sizing.amount,
                                        sizing.risk_amount, intent_id, details)
        if self.audit:
            self.store.log_decision(now, ctx.pair, "evaluate", decision.approved, decision.reasons, details)
        return decision

    def confirm_entry(
        self, now: datetime, pair: str, amount: float, rate: float, snap: PortfolioSnapshot,
        ctx: MarketContext | None,
    ) -> RiskDecision:
        """Final gate immediately before the order is sent. Requires a matching approval."""
        self._expire_intents(now)
        self.refresh(now, snap)
        reasons = self.global_block_reasons(now, snap)
        if ctx is None:
            reasons.append("no_market_context")
        else:
            reasons += self._pair_block_reasons(now, ctx, snap)

        approvals = [
            i for i in self.store.intents(pair=pair, statuses=(INTENT_APPROVED,))
            if ctx is not None and i["candle_ts"] == iso(ctx.signal_candle_open)
        ]
        requested = amount * rate
        intent = approvals[-1] if approvals else None
        if intent is None:
            reasons.append("no_risk_approval_for_this_candle")
        else:
            limit = intent["approved_stake"] * (1 + self.cfg.stake_tolerance_frac)
            if requested > limit:
                reasons.append(f"stake_exceeds_approval:{requested:.4f}>{limit:.4f}")
            if amount > intent["approved_amount"] * (1 + self.cfg.stake_tolerance_frac):
                reasons.append("amount_exceeds_approval")
        details = {"requested_stake": requested, "amount": amount, "rate": rate,
                   "intent": intent["intent_id"] if intent else None}
        if reasons:
            decision = RiskDecision(False, tuple(reasons), details=details)
        else:
            assert intent is not None
            self.store.set_intent_status(intent["intent_id"], INTENT_SUBMITTED, now)
            decision = RiskDecision(True, ("confirmed",), requested, amount,
                                    intent["risk_amount"], intent["intent_id"], details)
        if self.audit:
            self.store.log_decision(now, pair, "confirm", decision.approved, decision.reasons, details)
        return decision

    # ------------------------------------------------------------------ order lifecycle
    def on_entry_filled(self, now: datetime, pair: str, trade_id: int | None, order_id: str | None) -> None:
        for intent in self.store.intents(pair=pair, statuses=(INTENT_SUBMITTED, INTENT_UNRESOLVED)):
            self.store.set_intent_status(intent["intent_id"], INTENT_FILLED, now,
                                         trade_id=trade_id, order_id=order_id)

    def on_entry_cancelled(self, now: datetime, pair: str, note: str) -> None:
        for intent in self.store.intents(pair=pair, statuses=(INTENT_SUBMITTED, INTENT_UNRESOLVED)):
            self.store.set_intent_status(intent["intent_id"], INTENT_CANCELLED, now, note=note)

    def risk_for_trade(self, pair: str, trade_id: int | None, stake: float) -> float:
        """Risk-at-stop for an open trade; conservative fallback if no intent is recorded."""
        if trade_id is not None:
            rows = self.store.query(
                "SELECT risk_amount, approved_stake FROM intents WHERE trade_id=? ORDER BY created_at DESC LIMIT 1",
                (trade_id,),
            )
            if rows and rows[0]["approved_stake"] > 0:
                return rows[0]["risk_amount"] * max(1.0, stake / rows[0]["approved_stake"])
        return stake * (self.cfg.max_stop_frac + self.cfg.costs.round_trip)

    def _expire_intents(self, now: datetime) -> None:
        for intent in self.store.intents(statuses=(INTENT_APPROVED,)):
            if parse_iso(intent["expires_at"]) <= now:
                self.store.set_intent_status(intent["intent_id"], INTENT_EXPIRED, now)

    # ------------------------------------------------------------------ restart reconciliation
    def reconcile(
        self, now: datetime, open_trade_pairs: dict[str, int], pending_entry_pairs: set[str],
        exchange_issues: list[str],
    ) -> list[str]:
        """Reconcile persisted intents against Freqtrade's trade DB (and exchange, in live).

        ``open_trade_pairs``: pair -> trade_id for open trades. ``exchange_issues``: findings from
        exchange-side checks (unknown open orders, unexpected balances). Any issue keeps entries
        blocked; exchange issues are critical and require human review.
        """
        issues: list[str] = []
        for intent in self.store.intents(statuses=(INTENT_SUBMITTED, INTENT_UNRESOLVED)):
            pair = intent["pair"]
            if pair in open_trade_pairs:
                self.store.set_intent_status(intent["intent_id"], INTENT_FILLED, now,
                                             trade_id=open_trade_pairs[pair], note="reconciled")
            elif pair in pending_entry_pairs:
                continue  # order still working; normal lifecycle will resolve it
            elif self.runmode == "dry_run":
                # Simulated orders cannot exist outside the DB: the order was never sent.
                self.store.set_intent_status(intent["intent_id"], INTENT_CANCELLED, now,
                                             note="reconciled: no simulated order found")
            else:
                self.store.set_intent_status(intent["intent_id"], INTENT_UNRESOLVED, now,
                                             note="no trade/order found after restart")
                issues.append(f"unresolved_intent:{pair}")
        issues.extend(exchange_issues)
        if exchange_issues:
            self.halt(now, "reconciliation", "; ".join(exchange_issues), requires_human=True)
        if issues:
            self._event(now, SEVERITY_CRITICAL, "reconcile_failed", "; ".join(issues))
            self.reconciled = False
        else:
            self.reconciled = True
            self.store.set("reconciled_at", iso(now), now)
            self._event(now, SEVERITY_INFO, "reconciled", "state reconciled; entries may resume")
        return issues

    def resolve_intent_manually(self, now: datetime, intent_id: str, note: str) -> None:
        self.store.set_intent_status(intent_id, INTENT_CANCELLED, now, note=f"operator: {note}")
        self._event(now, SEVERITY_WARNING, "intent_resolved_by_operator", note, {"intent": intent_id})

    # ------------------------------------------------------------------ status
    def status(self, now: datetime) -> dict[str, Any]:
        cooldown = self.store.get("cooldown_until")
        return {
            "runmode": self.runmode,
            "kill_switch": killswitch.read(self.state_dir),
            "halts": self.halts(),
            "cooldown_until": cooldown if cooldown and now < parse_iso(cooldown) else None,
            "reconciled": self.reconciled,
            "hwm": self.store.get("hwm"),
            "day": self.store.get("day"),
            "day_start_equity": self.store.get("day_start_equity"),
            "limits": self.cfg.model_dump(mode="json"),
        }
