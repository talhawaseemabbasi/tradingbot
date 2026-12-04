"""Shared Freqtrade strategy base: wires the TradeMind risk engine into the real entry path.

Verified against Freqtrade 2026.11 source:
* ``execute_entry`` (live/dry, incl. force-entry API/Telegram/UI) and backtesting both call
  ``custom_stake_amount`` and then ``confirm_trade_entry`` for every initial entry.
* Both are wrapped by Freqtrade with *fail-open* defaults (exception -> proposed stake / True).
  Therefore every callback here catches all exceptions itself and returns the fail-closed value.
* ``Wallets.validate_stake_amount`` may raise a stake up to +30% to meet exchange minimums; the
  gate rejects any confirmed stake above the risk approval, and ``custom_stake_amount`` returns 0
  when the approved stake is below the minimum (skip, never round up).
* In backtesting, exit signals/custom_exit are evaluated at the candle OPEN before the stop
  (candle LOW); a gap below the stop is exited at the open by ``custom_exit`` (conservative).
"""

from __future__ import annotations

import logging
import math
import zlib
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
from freqtrade.enums import RunMode
from freqtrade.exchange import timeframe_to_seconds
from freqtrade.persistence import Order, Trade
from freqtrade.strategy import IStrategy, stoploss_from_absolute
from pandas import DataFrame

from trademind import features as F
from trademind.ft import order_journal as OJ
from trademind.notify import Notifier
from trademind.redact import install_redaction
from trademind.risk import killswitch
from trademind.risk.config import RiskConfig, load_risk_config
from trademind.risk.engine import (
    SEVERITY_CRITICAL,
    ClosedTrade,
    MarketContext,
    OpenPosition,
    PortfolioSnapshot,
    RiskEngine,
)
from trademind.risk.state import INTENT_SUBMITTED, INTENT_UNRESOLVED, RiskStateStore, iso

logger = logging.getLogger(__name__)

KNOWN_ORDER_STATUSES = {"open", "closed", "canceled", "cancelled", "expired", "rejected", None}

DEFAULT_PARAMS: dict[str, Any] = {
    "entry_margin": 0.001,
    "exit_threshold": 0.0,
    "stop_atr_mult": 2.0,
    "atr_period": 14,
    "tp_r_multiple": 1.5,
    "max_hold_candles": 8,
    "use_trend_filter": True,
    "min_atr_pct": 0.002,
    "max_atr_pct": 0.03,
}


class RiskInputError(RuntimeError):
    """Raised when inputs needed for a risk decision are missing (-> reject)."""


class TradeMindBaseStrategy(IStrategy):
    INTERFACE_VERSION = 3
    ENTRY_TAG = "tm_signal"

    can_short = False
    timeframe = "15m"
    process_only_new_candles = True
    use_exit_signal = True
    exit_profit_only = False
    ignore_roi_if_entry_signal = False
    # ROI disabled (take-profit is handled in custom_exit at the candle open).
    minimal_roi = {"0": 10.0}
    # Hard backstop; must equal risk.max_stop_frac (checked at bot_start, else entries halt).
    stoploss = -0.03
    use_custom_stoploss = True
    trailing_stop = False
    position_adjustment_enable = False
    startup_candle_count = 250

    @property
    def protections(self) -> list[dict[str, Any]]:
        """Freqtrade-native protections as defence-in-depth (the TradeMind engine is primary).
        Active in dry/live; in backtests only with --enable-protections (used by make backtest)."""
        return [
            {"method": "CooldownPeriod", "stop_duration_candles": 2},
            {"method": "StoplossGuard", "lookback_period_candles": 96, "trade_limit": 3,
             "stop_duration_candles": 96, "only_per_pair": False},
            {"method": "MaxDrawdown", "lookback_period_candles": 96 * 14, "trade_limit": 5,
             "stop_duration_candles": 96, "max_allowed_drawdown": 0.10},
        ]

    # ------------------------------------------------------------------ setup
    def bot_start(self, **kwargs: Any) -> None:
        install_redaction()
        self.tm_cfg: dict[str, Any] = self.config.get("trademind", {}) or {}
        self.tm_params: dict[str, Any] = {**DEFAULT_PARAMS, **(self.tm_cfg.get("strategy") or {})}
        rm = self.dp.runmode if self.dp else RunMode.OTHER
        self.tm_runmode = "live" if rm == RunMode.LIVE else "dry_run" if rm == RunMode.DRY_RUN else "backtest"
        self.tm_tf_s = timeframe_to_seconds(self.timeframe)
        self.risk_cfg: RiskConfig = load_risk_config(self.tm_cfg.get("risk_config", "config/risk.example.json"))

        if self.tm_runmode == "backtest":
            state_dir = Path(self.tm_cfg.get("backtest_state_dir", "user_data/state/backtest"))
            store = RiskStateStore(":memory:")
            self.notifier: Notifier | None = None
        else:
            state_dir = Path(self.tm_cfg.get("state_dir", "user_data/state/paper"))
            store = RiskStateStore(state_dir / "risk_state.sqlite")
            mode_label = "live" if self.tm_runmode == "live" else "paper"
            self.notifier = Notifier(mode_label) if self.tm_cfg.get("notifications", True) else None
        self.tm_state_dir = state_dir
        self.risk = RiskEngine(
            self.risk_cfg, store, state_dir, self.tm_runmode, type(self).__name__,
            on_event=self._on_risk_event, audit=self.tm_runmode != "backtest",
        )
        self._process_blocks: list[str] = []
        self._last_summary_day: str | None = None
        self._api_ok_last = True
        self._self_check()
        # LIVE only: write-ahead order journal + client order ids (dry-run/backtest never call ccxt create_order).
        self.order_journal: OJ.OrderJournal | None = None
        self._live_recon: dict[str, Any] = {"last": None, "pending": {}, "alerted": set()}
        if self.tm_runmode == "live":
            try:
                self.order_journal = OJ.startup_and_install(self.dp._exchange._api, state_dir / "order_journal.sqlite",
                                                            datetime.now(UTC))
            except Exception as exc:
                logger.exception("order journal could not be installed -> entries blocked")
                self._process_blocks.append(f"order_journal_unavailable:{type(exc).__name__}")
        logger.info("TradeMind %s started in %s mode (state: %s)", type(self).__name__, self.tm_runmode, state_dir)
        if self.notifier is not None:
            self.notifier.send("bot_started", f"{type(self).__name__} started ({self.tm_runmode})",
                               {"entry_blocks": "; ".join(self._process_blocks) or "none"})

    def _self_check(self) -> None:
        """Configuration consistency; any problem blocks entries for this process (fail closed)."""
        problems: list[str] = []
        mode = self.tm_cfg.get("mode", "paper")
        dry = bool(self.config.get("dry_run", True))
        if self.tm_runmode == "live" and (mode != "live" or dry):
            problems.append("live runmode requires trademind.mode=live and dry_run=false")
        if self.tm_runmode == "dry_run" and mode != "paper":
            problems.append("dry-run must use trademind.mode=paper")
        if self.risk_cfg.mode != ("live" if self.tm_runmode == "live" else "paper") and self.tm_runmode != "backtest":
            problems.append(f"risk config mode {self.risk_cfg.mode} does not match runmode {self.tm_runmode}")
        if not math.isclose(abs(self.stoploss), self.risk_cfg.max_stop_frac, rel_tol=1e-9):
            problems.append(f"strategy stoploss {self.stoploss} != -risk.max_stop_frac {self.risk_cfg.max_stop_frac}")
        if self.config.get("trading_mode", "spot") != "spot" or self.can_short:
            problems.append("spot long-only required")
        if self.config.get("position_adjustment_enable"):
            problems.append("position adjustment (averaging down) must be disabled")
        if self.config.get("force_entry_enable") and not self.risk_cfg.allow_force_entry:
            problems.append("force_entry_enable=true but risk.allow_force_entry=false")
        mot = self.config.get("max_open_trades", 0)
        if mot is None or mot < 0 or mot > self.risk_cfg.max_open_trades:
            problems.append("max_open_trades must be within risk.max_open_trades")
        if self.tm_cfg.get("shadow_only"):
            problems.append("shadow_only: this bot evaluates/retrains but never opens positions by design")
        if self.tm_runmode == "live":
            from trademind.live_guard import verify_and_consume_activation

            ok, msg = verify_and_consume_activation(self.tm_state_dir, self.config, root=Path.cwd())
            if not ok:
                problems.append(f"live activation: {msg}")
        for p in problems:
            self._block(f"config:{p}")

    def _block(self, reason: str) -> None:
        self._process_blocks.append(reason)
        now = datetime.now(UTC)
        self.risk._event(now, SEVERITY_CRITICAL, "process_block", reason)

    def _on_risk_event(self, severity: str, kind: str, message: str, details: dict[str, Any]) -> None:
        if self.notifier is not None and severity in ("warning", "critical"):
            self.notifier.send(kind, message, details)

    # ------------------------------------------------------------------ indicator helpers
    def add_risk_columns(self, df: DataFrame) -> DataFrame:
        p = self.tm_params
        df["tm_atr_pct"] = F.atr(df, int(p["atr_period"])) / df["close"]
        stop = (float(p["stop_atr_mult"]) * df["tm_atr_pct"]).clip(
            lower=self.risk_cfg.min_stop_frac, upper=self.risk_cfg.max_stop_frac
        )
        df["tm_stop_frac"] = stop.where(df["tm_atr_pct"].notna())
        df["tm_vol_ok"] = (df["tm_atr_pct"] >= float(p["min_atr_pct"])) & (df["tm_atr_pct"] <= float(p["max_atr_pct"]))
        df["tm_ema200"] = F.ema(df["close"], 200)
        return df

    def trend_ok(self, df: DataFrame) -> Any:
        if not self.tm_params.get("use_trend_filter", True):
            return np.ones(len(df), dtype=bool)
        cond = df["close"] > df["tm_ema200"]
        if "ema50_1h" in df.columns and "ema200_1h" in df.columns:
            cond &= df["ema50_1h"] > df["ema200_1h"]
        return cond.fillna(False)

    def entry_threshold(self) -> float:
        return self.risk_cfg.costs.round_trip + float(self.tm_params["entry_margin"])

    # ------------------------------------------------------------------ model validity (override)
    def model_validity(self, pair: str, row: Any, now: datetime) -> tuple[bool, str]:
        return True, "no_model"

    # ------------------------------------------------------------------ adapters
    def _is_backtest(self) -> bool:
        return getattr(self, "tm_runmode", "backtest") == "backtest"

    def _last_row(self, pair: str) -> Any:
        df, _ = self.dp.get_analyzed_dataframe(pair, self.timeframe)
        if df is None or len(df) == 0:
            raise RiskInputError(f"no analyzed dataframe for {pair}")
        return df.iloc[-1]

    def _mark_price(self, pair: str, fallback: float) -> float:
        try:
            px = float(self._last_row(pair)["close"])
            return px if math.isfinite(px) and px > 0 else fallback
        except Exception:
            return fallback

    def _market_limits(self, pair: str) -> tuple[float | None, float | None, float | None]:
        market = self.dp.market(pair) or {}
        limits = market.get("limits") or {}
        min_cost = (limits.get("cost") or {}).get("min")
        min_amount = (limits.get("amount") or {}).get("min")
        prec = (market.get("precision") or {}).get("amount")
        step: float | None = None
        if prec is not None:
            mode = getattr(getattr(self.dp, "_exchange", None), "precisionMode", None)
            # ccxt: DECIMAL_PLACES=2, SIGNIFICANT_DIGITS=3, TICK_SIZE=4
            if mode == 2:
                step = 10 ** (-int(prec))
            elif mode == 4 or float(prec) < 1:
                step = float(prec)
        return min_cost, min_amount, step

    def _spread(self, pair: str) -> tuple[float | None, bool]:
        if self._is_backtest():
            return None, True
        try:
            ob = self.dp.orderbook(pair, 1)
            bid, ask = float(ob["bids"][0][0]), float(ob["asks"][0][0])
            mid = (bid + ask) / 2
            if not (bid > 0 and ask >= bid):
                return None, False
            if not getattr(self, "_api_ok_last", True):
                self._api_ok_last = True
                self.risk._event(datetime.now(UTC), "info", "exchange_connectivity_restored", pair)
            return (ask - bid) / mid, True
        except Exception as exc:
            logger.warning("orderbook fetch failed for %s: %s", pair, type(exc).__name__)
            if getattr(self, "_api_ok_last", True):
                self._api_ok_last = False
                self.risk._event(datetime.now(UTC), "warning", "exchange_connectivity",
                                 f"orderbook fetch failed for {pair}: {type(exc).__name__}; entries blocked")
            return None, False

    def _market_context(self, pair: str, now: datetime, rate: float, entry_tag: str | None) -> MarketContext:
        row = self._last_row(pair)
        candle_open = row["date"].to_pydatetime()
        if candle_open.tzinfo is None:
            candle_open = candle_open.replace(tzinfo=UTC)
        has_signal = int(row.get("enter_long", 0) or 0) == 1 and row.get("enter_tag") == self.ENTRY_TAG
        stop = row.get("tm_stop_frac")
        stop_frac = float(stop) if stop is not None and math.isfinite(float(stop)) else float("nan")
        model_ok, model_reason = self.model_validity(pair, row, now)
        spread, api_ok = self._spread(pair)
        min_cost, min_amount, step = self._market_limits(pair)
        return MarketContext(
            pair=pair, price=float(rate), signal_candle_open=candle_open,
            signal_candle_close=candle_open + timedelta(seconds=self.tm_tf_s), has_signal=has_signal,
            entry_tag=entry_tag, expected_tag=self.ENTRY_TAG, stop_frac=stop_frac, model_valid=model_ok,
            model_reason=model_reason, spread_frac=spread, api_healthy=api_ok, min_notional=min_cost,
            min_amount=min_amount, amount_step=step,
        )

    def _snapshot(self, now: datetime) -> PortfolioSnapshot:
        open_trades = Trade.get_trades_proxy(is_open=True)
        closed_trades = Trade.get_trades_proxy(is_open=False)
        realized = float(sum((t.close_profit_abs or 0.0) for t in closed_trades))
        fees = float(sum((t.fee_open_cost or 0.0) + (t.fee_close_cost or 0.0) for t in [*open_trades, *closed_trades]))
        unrealized = 0.0
        positions: list[OpenPosition] = []
        open_stake = 0.0
        for t in open_trades:
            if t.amount and t.amount > 0:
                unrealized += float(t.calc_profit(self._mark_price(t.pair, t.open_rate)))
            entry_open = [o for o in t.orders if o.ft_order_side == t.entry_side and o.ft_is_open]
            age = None
            if entry_open:
                od = entry_open[0].order_date_utc
                age = (now - od).total_seconds() if od else None
            unknown = any(o.status not in KNOWN_ORDER_STATUSES for o in t.orders)
            stake = float(t.stake_amount or 0.0)
            open_stake += stake
            positions.append(OpenPosition(
                pair=t.pair, stake=stake, risk_amount=self.risk.risk_for_trade(t.pair, t.id, stake),
                has_pending_entry=bool(entry_open), pending_entry_age_s=age, order_state_unknown=unknown,
                trade_id=t.id,
            ))
        starting = float(self.wallets.get_starting_balance()) if self.wallets else 0.0
        equity = starting + realized + unrealized
        stake_ccy = self.config["stake_currency"]
        free = float(self.wallets.get_free(stake_ccy)) if self.wallets else 0.0
        available = min(free, max(0.0, starting + realized - open_stake))
        consistent, detail = self._balance_consistency(open_trades, free)
        closed = tuple(sorted(
            (ClosedTrade(t.close_date_utc, float(t.close_profit_abs or 0.0)) for t in closed_trades if t.close_date),
            key=lambda c: c.close_time,
        ))
        return PortfolioSnapshot(equity, realized, unrealized, fees, available, tuple(positions), closed,
                                 consistent, detail)

    def _balance_consistency(self, open_trades: list[Trade], free_stake: float) -> tuple[bool, str]:
        if free_stake < -1e-8:
            return False, f"negative free balance {free_stake}"
        if self.tm_runmode != "live" or not self.wallets:
            return True, ""
        tol = self.risk_cfg.balance_tolerance_frac
        balances = self.wallets.get_all_balances()
        for t in open_trades:
            base = t.safe_base_currency
            have = float(balances[base].total) if base in balances else 0.0
            if t.amount and have < t.amount * (1 - tol):
                return False, f"missing_position:{base} have={have} expected={t.amount}"
        return True, ""

    # ------------------------------------------------------------------ loop hooks (dry/live)
    def bot_loop_start(self, current_time: datetime, **kwargs: Any) -> None:
        if self._is_backtest():
            return
        try:
            now = current_time.astimezone(UTC)
            if not self.risk.reconciled:
                self._reconcile(now)
            if self.tm_runmode == "live":
                self._live_reconcile(now)
            self._sweep_intents(now)
            snap = self._snapshot(now)
            metrics = self.risk.refresh(now, snap)
            last_candles = {}
            for pair in self.dp.current_whitelist():
                try:
                    last_candles[pair] = iso(self._last_row(pair)["date"].to_pydatetime())
                except Exception:
                    last_candles[pair] = None
            self.risk.store.set("heartbeat", {
                "ts": iso(now), "mode": self.tm_runmode, "open_trades": len(snap.open_positions),
                "equity": snap.equity, "last_candle": last_candles, "process_blocks": self._process_blocks,
            }, now)
            self._daily_summary(now, metrics, snap)
        except Exception:
            logger.exception("bot_loop_start bookkeeping failed; entries will be re-validated per order")

    def _reconcile(self, now: datetime) -> None:
        open_trades = Trade.get_trades_proxy(is_open=True)
        open_pairs = {t.pair: t.id for t in open_trades}
        pending = {t.pair for t in open_trades
                   if any(o.ft_order_side == t.entry_side and o.ft_is_open for o in t.orders)}
        issues: list[str] = []
        if self.tm_runmode == "live":
            issues = self._exchange_reconciliation(open_trades)
        self.risk.reconcile(now, open_pairs, pending, issues)

    def _exchange_reconciliation(self, open_trades: list[Trade]) -> list[str]:
        """Live only: compare exchange open orders and balances with the trade DB (fail closed)."""
        issues: list[str] = []
        exchange = getattr(self.dp, "_exchange", None)
        if exchange is None:
            return ["exchange_unavailable_for_reconciliation"]
        known_ids = {o.order_id for t in Trade.get_trades_proxy() for o in t.orders if o.order_id}
        for pair in self.dp.current_whitelist():
            try:
                orders = exchange._api.fetch_open_orders(pair)
            except Exception as exc:
                issues.append(f"cannot_verify_open_orders:{pair}:{type(exc).__name__}")
                continue
            for o in orders:
                if o.get("id") not in known_ids:
                    issues.append(f"unknown_open_order:{pair}:{o.get('id')}")
        try:
            self.wallets.update()
            balances = self.wallets.get_all_balances()
        except Exception as exc:
            return [*issues, f"cannot_fetch_balances:{type(exc).__name__}"]
        held = {t.safe_base_currency: float(t.amount or 0) for t in open_trades}
        for pair in self.dp.current_whitelist():
            base = pair.split("/")[0]
            total = float(balances[base].total) if base in balances else 0.0
            excess = total - held.get(base, 0.0)
            min_cost, _, _ = self._market_limits(pair)
            px = self._mark_price(pair, 0.0)
            if px > 0 and excess * px > max(min_cost or 0.0, 1.0):
                issues.append(f"unexpected_position:{base}:{excess:.8f}")
            if held.get(base) and total < held[base] * (1 - self.risk_cfg.balance_tolerance_frac):
                issues.append(f"missing_position:{base}")
        return issues

    # ------------------------------------------------------------------ live order reconciliation
    def _journal_blocks(self, now: datetime) -> list[str]:
        j = getattr(self, "order_journal", None)
        if j is None:
            return []
        try:
            reasons = j.blocking_reasons(now.astimezone(UTC))
        except Exception as exc:  # journal unreadable -> fail closed
            return [f"order_journal_unreadable:{type(exc).__name__}"]
        ex = getattr(getattr(self, "dp", None), "_exchange", None)
        if ex is not None and not OJ.is_installed(getattr(ex, "_api", None)):
            reasons.append("order_journal_not_installed_on_exchange_client")  # orders would bypass the journal
        return reasons

    def _known_order_ids(self) -> set[str]:
        return {o.order_id for t in Trade.get_trades_proxy() for o in t.orders if o.order_id}

    def _alert(self, key: str, kind: str, message: str, details: dict[str, Any] | None = None) -> None:
        if key in self._live_recon["alerted"]:
            return
        self._live_recon["alerted"].add(key)
        if self.notifier:
            self.notifier.send(kind, message, details or {})

    def _live_reconcile(self, now: datetime, period_s: float = 900.0) -> None:
        """LIVE: resolve ambiguous orders by client order id every loop; full exchange check every 15 minutes."""
        j = self.order_journal
        exchange = getattr(self.dp, "_exchange", None)
        if j is not None and exchange is not None:
            try:
                for ev in OJ.reconcile(exchange._api, j, self._known_order_ids(), now):
                    if ev["kind"] == "not_placed" and ev["purpose"] == "entry":
                        self.risk.on_entry_cancelled(now, ev["symbol"], "exchange lookup by client order id: never placed")
                    elif ev["kind"] in ("orphan_fill", "orphan_open", "orphan_protective", "inconsistent", "unresolved"):
                        self.risk._event(now, SEVERITY_CRITICAL, "order_reconciliation_failed",
                                         f"{ev['symbol']} {ev['purpose']} {ev['kind']}: entries blocked", ev)
                        self._alert(f"{ev['kind']}:{ev['coid']}", "order_reconciliation_failed",
                                    f"{ev['symbol']} {ev['purpose']} order {ev['kind']} - new entries blocked; see RUNBOOK",
                                    {"client_order_id": ev["coid"], "detail": ev.get("detail", "")})
            except Exception:
                logger.exception("order journal reconciliation failed (entries stay blocked while orders are uncertain)")
        last = self._live_recon["last"]
        if last is not None and (now - last).total_seconds() < period_s:
            return
        self._live_recon["last"] = now
        open_trades = Trade.get_trades_proxy(is_open=True)
        issues = self._exchange_reconciliation(open_trades) + self._protective_stop_issues(open_trades, now)
        # A finding must persist on two consecutive checks (>= 15 min apart) before it halts entries: an order
        # that is filling right now can briefly look like an unexpected balance.
        persisted = [i for i in issues if i in self._live_recon["pending"]]
        self._live_recon["pending"] = {i: True for i in issues}
        if persisted:
            self.risk.halt(now, "reconciliation", "; ".join(persisted), requires_human=True)
            kind = "unexpected_balance" if any("position" in i for i in persisted) else "order_reconciliation_failed"
            self._alert(f"recon:{sorted(persisted)}", kind, "exchange state differs from the trade DB - entries halted",
                        {"issues": "; ".join(persisted)[:500]})

    def _protective_stop_issues(self, open_trades: list[Trade], now: datetime, grace_s: float = 600.0) -> list[str]:
        if not self.config.get("order_types", {}).get("stoploss_on_exchange"):
            return []
        out = []
        for t in open_trades:
            opened = t.open_date_utc
            has_stop = any(o.ft_order_side == "stoploss" and o.ft_is_open for o in t.orders)
            if not has_stop and opened and (now - opened).total_seconds() > grace_s:
                out.append(f"missing_protective_stop:{t.pair}")
        return out

    def _sweep_intents(self, now: datetime) -> None:
        """Resolve submitted intents whose order lifecycle finished without a fill callback."""
        open_trades = {t.pair: t for t in Trade.get_trades_proxy(is_open=True)}
        timeout = timedelta(minutes=self.risk_cfg.max_entry_order_age_minutes)
        for intent in self.risk.store.intents(statuses=(INTENT_SUBMITTED,)):
            pair = intent["pair"]
            created = datetime.fromisoformat(intent["created_at"])
            t = open_trades.get(pair)
            if t is not None and not any(o.ft_order_side == t.entry_side and o.ft_is_open for o in t.orders):
                if t.amount and t.amount > 0:
                    self.risk.on_entry_filled(now, pair, t.id, None)
                    if t.get_custom_data("tm_stop_frac") is None:
                        self._store_trade_stop(t, intent)
            elif t is None and now - created > timedelta(minutes=2):
                if self.tm_runmode == "dry_run":
                    self.risk.on_entry_cancelled(now, pair, "no simulated trade exists")
                elif self._entry_order_cancelled_since(pair, created):
                    self.risk.on_entry_cancelled(now, pair, "entry order cancelled/expired")
                elif now - created > timeout:
                    self.risk.store.set_intent_status(intent["intent_id"], INTENT_UNRESOLVED, now,
                                                      note="no trade/order found")
                    self.risk._event(now, SEVERITY_CRITICAL, "unresolved_intent",
                                     f"{pair}: submitted entry has no trade or order; entries blocked")

    @staticmethod
    def _entry_order_cancelled_since(pair: str, since: datetime) -> bool:
        try:
            orders = Order.session.scalars(  # type: ignore[attr-defined]
                Order.query.filter(Order.ft_pair == pair)  # type: ignore[attr-defined]
            ).all()
        except Exception:
            orders = []
            for t in Trade.get_trades_proxy(pair=pair):
                orders.extend(t.orders)
        for o in orders:
            od = o.order_date_utc
            if od and od >= since - timedelta(minutes=1) and o.status in ("canceled", "cancelled", "expired", "rejected"):
                return True
        return False

    def _daily_summary(self, now: datetime, metrics: dict[str, Any], snap: PortfolioSnapshot) -> None:
        day = now.date().isoformat()
        if self._last_summary_day is None:
            self._last_summary_day = self.risk.store.get("last_summary_day") or day
            if self.risk.store.get("last_summary_day") is None:
                self.risk.store.set("last_summary_day", day, now)
            return
        if day != self._last_summary_day:
            self._last_summary_day = day
            self.risk.store.set("last_summary_day", day, now)
            if self.notifier:
                self.notifier.send("daily_summary", f"UTC day rolled to {day}", {
                    "equity": round(snap.equity, 4), "realized": round(snap.realized_pnl, 4),
                    "unrealized": round(snap.unrealized_pnl, 4), "fees": round(snap.fees_paid, 4),
                    "drawdown": f"{metrics['drawdown']:.2%}", "open_trades": len(snap.open_positions),
                    "halts": list(self.risk.halts()),
                })

    # ------------------------------------------------------------------ entry path (fail closed)
    def custom_stake_amount(self, pair: str, current_time: datetime, current_rate: float,
                            proposed_stake: float, min_stake: float | None, max_stake: float,
                            leverage: float, entry_tag: str | None, side: str, **kwargs: Any) -> float:
        try:
            if side != "long" or self._process_blocks:
                if self._process_blocks and not self._is_backtest():
                    self.risk.store.log_decision(current_time, pair, "evaluate", False, self._process_blocks, {})
                return 0.0
            jb = self._journal_blocks(current_time)
            if jb:
                self.risk.store.log_decision(current_time, pair, "evaluate", False, jb[:5], {})
                return 0.0
            ctx = self._market_context(pair, current_time, current_rate, entry_tag)
            snap = self._snapshot(current_time)
            dec = self.risk.evaluate_entry(current_time, ctx, snap)
            if not dec.approved:
                return 0.0
            stake = min(dec.stake, max_stake)
            if min_stake is not None and stake < min_stake:
                if not self._is_backtest():
                    self.risk.store.log_decision(current_time, pair, "evaluate", False,
                                                 [f"below_freqtrade_min_stake:{stake:.4f}<{min_stake:.4f}"], {})
                return 0.0
            return stake
        except Exception:
            logger.exception("risk evaluation error for %s -> stake 0 (fail-closed)", pair)
            return 0.0

    def confirm_trade_entry(self, pair: str, order_type: str, amount: float, rate: float,
                            time_in_force: str, current_time: datetime, entry_tag: str | None,
                            side: str, **kwargs: Any) -> bool:
        try:
            if side != "long" or self._process_blocks or self._journal_blocks(current_time):
                return False
            if self._is_backtest() and self._simulated_missed_fill(pair, current_time):
                return False
            ctx = self._market_context(pair, current_time, rate, entry_tag)
            snap = self._snapshot(current_time)
            return bool(self.risk.confirm_entry(current_time, pair, amount, rate, snap, ctx).approved)
        except Exception:
            logger.exception("risk gate error for %s -> entry rejected (fail-closed)", pair)
            return False

    def _simulated_missed_fill(self, pair: str, now: datetime) -> bool:
        rate = float(self.tm_cfg.get("backtest_missed_fill_rate", 0.0) or 0.0)
        if rate <= 0:
            return False
        h = zlib.crc32(f"{pair}|{int(now.timestamp())}|missed".encode()) / 2**32
        return h < rate

    def check_entry_timeout(self, pair: str, trade: Trade, order: Order, current_time: datetime,
                            **kwargs: Any) -> bool:
        """Cancel still-open entry orders when entries are blocked. Partial fills remain as a normal
        position whose stop/exits stay managed by Freqtrade."""
        try:
            if killswitch.is_engaged(self.tm_state_dir) or self.risk.halts():
                logger.warning("cancelling pending entry for %s: kill switch / halt active", pair)
                return True
        except Exception:
            logger.exception("check_entry_timeout error -> cancelling pending entry (safe side)")
            return True
        return False

    def order_filled(self, pair: str, trade: Trade, order: Order, current_time: datetime, **kwargs: Any) -> None:
        try:
            if order.ft_order_side == trade.entry_side:
                intents = self.risk.store.intents(pair=pair, statuses=(INTENT_SUBMITTED, INTENT_UNRESOLVED))
                self._store_trade_stop(trade, intents[-1] if intents else None)
                self.risk.on_entry_filled(current_time, pair, trade.id, order.order_id)
                if self.notifier:
                    self.notifier.send("entry_filled", f"{pair} {order.safe_filled:.8f} @ {order.safe_price:.6f}",
                                       {"trade_id": trade.id, "stake": round(trade.stake_amount, 4)})
            elif self.notifier:
                self.notifier.send("exit_filled", f"{pair} @ {order.safe_price:.6f}",
                                   {"trade_id": trade.id, "reason": trade.exit_reason})
        except Exception:
            logger.exception("order_filled bookkeeping failed for %s", pair)

    def _store_trade_stop(self, trade: Trade, intent: dict[str, Any] | None) -> None:
        stop = intent["stop_frac"] if intent else self.risk_cfg.max_stop_frac
        trade.set_custom_data("tm_stop_frac", float(stop))
        if intent:
            trade.set_custom_data("tm_intent_id", intent["intent_id"])

    # ------------------------------------------------------------------ exits
    def _trade_stop_frac(self, trade: Trade) -> float:
        try:
            v = trade.get_custom_data("tm_stop_frac")
            if v is not None and math.isfinite(float(v)) and 0 < float(v) <= self.risk_cfg.max_stop_frac:
                return float(v)
        except Exception:
            logger.exception("custom data lookup failed")
        return self.risk_cfg.max_stop_frac

    def custom_stoploss(self, pair: str, trade: Trade, current_time: datetime, current_rate: float,
                        current_profit: float, after_fill: bool, **kwargs: Any) -> float | None:
        try:
            # Absolute stop price = entry price x (1 - stop distance), exactly what the risk engine sized for.
            # (V3 fix: stoploss_from_open() treats the fee-inclusive current_profit as a price ratio, which placed
            # every stop ~2 x fee = ~30 bp tighter than intended - found by the V3 execution-parity reconciliation.)
            stop_rate = trade.open_rate * (1 - self._trade_stop_frac(trade))
            return stoploss_from_absolute(stop_rate, current_rate, is_short=trade.is_short, leverage=trade.leverage)
        except Exception:
            logger.exception("custom_stoploss failed; keeping existing stop")
            return None

    def custom_exit(self, pair: str, trade: Trade, current_time: datetime, current_rate: float,
                    current_profit: float, **kwargs: Any) -> str | None:
        try:
            stop_frac = self._trade_stop_frac(trade)
            stop_price = trade.open_rate * (1 - stop_frac)
            if current_rate <= stop_price:
                return "stop_gap_exit"  # price already through the stop (gap / failed stop order)
            if current_profit >= float(self.tm_params["tp_r_multiple"]) * stop_frac:
                return "take_profit"
            held = (current_time - trade.open_date_utc).total_seconds() / self.tm_tf_s
            if held >= int(self.tm_params["max_hold_candles"]):
                return "time_limit"
        except Exception:
            logger.exception("custom_exit failed for %s", pair)
        return None

    # ------------------------------------------------------------------ signal audit
    def record_signal(self, df: DataFrame, pair: str, prediction_col: str | None) -> None:
        if self._is_backtest() or df.empty:
            return
        try:
            row = df.iloc[-1]
            pred = float(row[prediction_col]) if prediction_col and prediction_col in df else None
            self.risk.store.record_signal(
                pair, row["date"].to_pydatetime(), pred if pred is None or math.isfinite(pred) else None,
                self.entry_threshold() if prediction_col else None,
                _int_or_none(row["do_predict"]) if "do_predict" in df else None,
                _int_or_none(row.get("enter_long")) == 1,  # enter_long is NaN on candles without a signal
                self._model_ts(pair),
                {"stop_frac": _f(row.get("tm_stop_frac")), "atr_pct": _f(row.get("tm_atr_pct")),
                 "vol_ok": bool(row.get("tm_vol_ok", False))},
                datetime.now(UTC),
            )
        except Exception:
            logger.exception("signal audit failed for %s", pair)

    def _model_ts(self, pair: str) -> str | None:
        return None


def _int_or_none(v: Any) -> int | None:
    x = _f(v)
    return None if x is None else int(x)


def _f(v: Any) -> float | None:
    try:
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None
