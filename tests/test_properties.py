"""Property-based tests (seeded random generation; no extra dependency) + deployment recovery checks."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from trademind.research.simulator import CostModel, outcomes
from trademind.research.strategies_v2 import Signals
from trademind.risk.sizing import SizingInputs, compute_position_size, round_down_to_step

ROOT = Path(__file__).resolve().parents[1]
RNG = np.random.default_rng(20261204)


@pytest.mark.parametrize("i", range(400))
def test_sizing_invariants_hold_for_random_inputs(i: int) -> None:
    r = RNG
    inp = SizingInputs(
        equity=float(r.uniform(1, 10000)), available_cash=float(r.uniform(0, 10000)), price=float(r.uniform(0.01, 100000)),
        stop_frac=float(r.uniform(0.001, 0.2)), cost_frac=float(r.uniform(0, 0.01)), risk_per_trade_frac=0.005,
        open_risk=float(r.uniform(0, 50)), max_open_risk_frac=0.01, open_exposure=float(r.uniform(0, 10000)),
        max_portfolio_exposure_frac=1.0, max_trade_exposure_frac=0.5, fee_reserve_frac=0.01,
        min_notional=float(r.choice([5.0, 10.0])), min_amount=1e-5, amount_step=float(r.choice([1e-5, 1e-4, 0.01, 1.0])))
    res = compute_position_size(inp)
    if not res.approved:
        assert res.stake == 0 and res.amount == 0
        return
    loss = inp.stop_frac + inp.cost_frac
    assert res.risk_amount <= inp.equity * inp.risk_per_trade_frac + 1e-9                     # never > per-trade risk
    assert res.risk_amount <= inp.equity * inp.max_open_risk_frac - inp.open_risk + 1e-9       # never > aggregate risk
    assert res.stake <= inp.available_cash * (1 - inp.fee_reserve_frac) + 1e-9                 # never > cash after reserve
    assert res.stake <= inp.equity * inp.max_trade_exposure_frac + 1e-9
    assert res.stake <= inp.equity * inp.max_portfolio_exposure_frac - inp.open_exposure + 1e-9
    assert res.stake >= inp.min_notional - 1e-9                                                # min notional respected
    assert abs(res.risk_amount - res.stake * loss) < 1e-9


@pytest.mark.parametrize("i", range(200))
def test_round_down_never_exceeds_input(i: int) -> None:
    amount = float(RNG.uniform(0, 1000))
    step = float(RNG.choice([1e-8, 1e-5, 0.001, 0.1, 0.5, 1.0, 10.0]))
    out = round_down_to_step(amount, step)
    assert 0 <= out <= amount + 1e-12 and amount - out < step + 1e-9


def test_simulator_invariants_on_random_paths() -> None:
    for seed in range(30):
        r = np.random.default_rng(seed)
        n = 400
        close = 100 * np.exp(np.cumsum(r.normal(0, 0.01, n)))
        o = np.concatenate([[100.0], close[:-1]])
        h = np.maximum(o, close) * (1 + np.abs(r.normal(0, 0.004, n)))
        lo = np.minimum(o, close) * (1 - np.abs(r.normal(0, 0.004, n)))
        stop = np.full(n, float(r.uniform(0.005, 0.05)))
        tp = float(r.choice([1.5, 2.0, 3.0]))
        ex = r.random(n) < 0.02
        sig = Signals(np.zeros(n, bool), ex, stop, tp, int(r.integers(3, 40)))
        bars = np.sort(r.choice(np.arange(n - 2), 40, replace=False))
        c = CostModel(0.0015, 0.0005)
        out = outcomes(o, h, lo, close, sig, bars, c)
        assert np.all(out.entry_bar == out.signal_bar + 1)                       # never same-candle entry
        assert np.all(out.exit_bar >= out.entry_bar)
        stop_px = out.entry_px * (1 - out.stop)
        is_stop = np.isin(out.reason, [0, 1])
        # Stop fills are at or below the stop price (never better); target fills never above target.
        assert np.all(out.exit_px[is_stop] <= stop_px[is_stop] + 1e-9)
        tgt = out.reason == 2
        assert np.all(out.exit_raw[tgt] <= (out.entry_px * (1 + tp * out.stop))[tgt] + 1e-9)
        # Loss on a stop is at least the stop distance plus both cost sides (never optimistic).
        assert np.all(out.ret_net[is_stop] <= -(out.stop[is_stop]) + 1e-9)
        assert np.all(out.ret_net <= out.exit_raw / out.entry_px - 1)               # costs always reduce returns


@pytest.mark.parametrize("i", range(60))
def test_risk_engine_never_approves_above_limits(i: int, tmp_path: Path) -> None:
    from trademind.risk.config import load_risk_config
    from trademind.risk.engine import MarketContext, OpenPosition, PortfolioSnapshot, RiskEngine
    from trademind.risk.state import RiskStateStore

    r = np.random.default_rng(1000 + i)
    cfg = load_risk_config(ROOT / "config" / "risk.example.json")
    e = RiskEngine(cfg, RiskStateStore(":memory:"), tmp_path, "dry_run", "P")
    e.reconciled = True
    now = datetime(2026, 1, 5, 12, tzinfo=UTC)
    eq = float(r.uniform(20, 5000))
    pos = tuple(OpenPosition("ETH/USDT", float(r.uniform(0, eq * 0.5)), float(r.uniform(0, eq * 0.012)))
                for _ in range(int(r.integers(0, 2))))
    snap = PortfolioSnapshot(eq, 0.0, 0.0, 0.0, float(r.uniform(0, eq)), pos)
    co = now - timedelta(minutes=15)
    ctx = MarketContext("BTC/USDT", float(r.uniform(100, 90000)), co, co + timedelta(minutes=15), bool(r.random() < 0.8),
                        "t", "t", float(r.uniform(0.002, 0.05)), bool(r.random() < 0.9), spread_frac=float(r.uniform(0, 0.004)),
                        min_notional=5.0, min_amount=1e-5, amount_step=1e-5)
    d = e.evaluate_entry(now, ctx, snap)
    if d.approved:
        open_risk = sum(p.risk_amount for p in pos)
        assert d.risk_amount <= eq * cfg.risk_per_trade_frac + 1e-9
        assert d.risk_amount + open_risk <= eq * cfg.max_open_risk_frac + 1e-6
        assert ctx.has_signal and ctx.model_valid and cfg.min_stop_frac <= ctx.stop_frac <= cfg.max_stop_frac
        assert ctx.spread_frac is None or ctx.spread_frac <= cfg.max_spread_frac


def test_compose_recovery_and_resource_policies() -> None:
    compose = (ROOT / "docker-compose.yml").read_text()
    blocks: dict[str, str] = {}
    current = None
    for line in compose.splitlines():
        m = re.match(r"^  ([a-z0-9-]+):\s*$", line)
        if m:
            current = m.group(1)
            blocks[current] = ""
        elif current and (line.startswith("    ") or not line.strip()):
            blocks[current] += line + "\n"
        elif not line.startswith(" "):
            current = None
    for svc in ("tradebot", "tradebot-ai-shadow", "tradebot-scheduler", "tradebot-api"):
        assert "restart: unless-stopped" in blocks[svc], svc          # 24/7: restarts after crashes/reboots
        assert "mem_limit:" in blocks[svc] and "cpus:" in blocks[svc], svc
    assert "healthcheck:" in blocks["tradebot"] and "healthcheck:" in blocks["tradebot-scheduler"]
    assert 'restart: "no"' in blocks["tradebot-live"] and 'profiles: ["live"]' in blocks["tradebot-live"]
    assert "max-size" in compose  # log rotation


def test_db_touching_operator_commands_run_inside_the_bot_container() -> None:
    mk = (ROOT / "Makefile").read_text()
    for target in ("status:", "kill:", "unkill:", "paper-report:"):
        body = mk.split("\n" + target, 1)[1].split("\n\n", 1)[0]
        assert "$(BOT_UP)" in body and "docker compose exec" in mk, target
