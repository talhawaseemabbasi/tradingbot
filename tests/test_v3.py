"""V3: frozen experiment registries, C3 breakout family, trailing exit parity, active windows, relative momentum."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from conftest import make_ohlcv
from ft_fixtures import ROOT

from trademind.decision import frozen_hash, load_registry
from trademind.research import features_v2 as FV
from trademind.research.simulator import CostModel, outcomes
from trademind.research.strategies_v2 import StrategyConfig, signals
from trademind.research_v3.simulator_v3 import outcomes_v3
from trademind.research_v3.strategies_v3 import SignalsV3, grid_v3, signals_v3

sys.path.insert(0, str(ROOT / "user_data" / "strategies"))
sys.path.insert(0, str(ROOT / "scripts"))


def _exp_entry(**kw):  # type: ignore[no-untyped-def]
    e = {"id": "x1", "experiment_id": "EXP_T_v1", "version": "v1", "family": "C_breakout", "tf": "1h",
         "params": {"n": 55, "vz_min": 1.5, "stop_atr": 2.0}, "allowed_regimes": [], "relative_momentum": False,
         "active_from": None, "active_to": None, "mode": "experiment"}
    e.update(kw)
    e["frozen_hash"] = frozen_hash(e)
    return e


def test_experiment_registry_requires_matching_frozen_hash(tmp_path: Path) -> None:
    reg, gates = tmp_path / "r.json", tmp_path / "g.json"
    good = _exp_entry()
    tampered = _exp_entry(id="x2")
    tampered["params"] = {"n": 20, "vz_min": 1.5, "stop_atr": 2.0}  # edited after freezing
    unversioned = _exp_entry(id="x3")
    del unversioned["version"]
    reg.write_text(json.dumps({"strategies": [good, tampered, unversioned]}))
    ok, problems = load_registry(reg, gates, "experiment")
    assert [s.id for s in ok] == ["x1"] and ok[0].mode == "experiment"
    assert any("frozen_hash mismatch" in p for p in problems) and any("experiment_id and version" in p for p in problems)
    # experiment entries are never loaded as approved paper or shadow strategies
    assert load_registry(reg, gates, "paper")[0] == [] and load_registry(reg, gates, "shadow")[0] == []


def test_frozen_experiment_accounts_verify() -> None:
    import v3_experiments

    assert v3_experiments.verify() == []
    ids = sorted(p.name for p in (ROOT / "config" / "experiments").glob("EXP_*"))
    assert ids == ["EXP_ADAPT4H_v1", "EXP_BO1H_v1", "EXP_BO4H_V3_v1", "EXP_BO4H_v1", "EXP_MOM4H_v1"]
    for i in ids:
        o = json.loads((ROOT / "config" / "experiments" / i / "override.json").read_text())
        r = json.loads((ROOT / "config" / "experiments" / i / "risk.json").read_text())
        base = json.loads((ROOT / "config" / "risk.example.json").read_text())
        assert o["dry_run"] is True and o["dry_run_wallet"] == 100 and o["api_server"]["enabled"] is False
        assert o["trademind"]["state_dir"].endswith(i) and i in o["db_url"]
        # identical risk limits except the researched stop distance (risk per trade unchanged)
        diff = {k for k in base if k != "_comment" and base[k] != r[k]}
        assert diff == {"max_stop_frac"} and r["risk_per_trade_frac"] == base["risk_per_trade_frac"]


def test_c3_grid_is_the_preregistered_16_configs() -> None:
    reg = json.loads((ROOT / "config" / "research_v3.json").read_text())["v3_breakout_grid"]
    g = grid_v3()
    assert len(g) == reg["configs_per_timeframe"] == 16
    assert {k: sorted({str(c.p[k]) for c in g}) for k in reg["grid"]} == {k: sorted(str(v) for v in vals)
                                                                           for k, vals in reg["grid"].items()}


def test_c3_base_config_equals_v2_breakout() -> None:
    ind = FV.indicators(make_ohlcv(3000, seed=11))
    ind["reg_gate"] = "bull"
    c3 = signals_v3(StrategyConfig("C3_breakout", (("n", 55), ("exit", "donchian_half"), ("htf_trend", False),
                                                   ("quality_filter", False))), ind, "1h")
    v2 = signals(StrategyConfig("C_breakout", (("n", 55), ("vz_min", 1.5), ("stop_atr", 2.0))), ind, "1h")
    assert np.array_equal(c3.entry, v2.entry) and np.array_equal(c3.exit, v2.exit)
    assert np.allclose(c3.stop, v2.stop, equal_nan=True) and c3.hold == v2.hold and c3.tp_r is None


def test_c3_filters_only_remove_entries() -> None:
    ind = FV.indicators(make_ohlcv(3000, seed=12))
    rng = np.random.default_rng(0)
    ind["reg_gate"] = rng.choice(["bull", "stress"], len(ind))
    ind["htf_trend_up"] = rng.integers(0, 2, len(ind)).astype(float)
    base = signals_v3(StrategyConfig("C3_breakout", (("n", 20), ("exit", "trailing_3atr"), ("htf_trend", False),
                                                     ("quality_filter", False))), ind, "4h")
    filt = signals_v3(StrategyConfig("C3_breakout", (("n", 20), ("exit", "trailing_3atr"), ("htf_trend", True),
                                                     ("quality_filter", True))), ind, "4h")
    assert not (filt.entry & ~base.entry).any()
    assert not filt.entry[(ind["reg_gate"] == "stress").to_numpy()].any()
    assert not filt.entry[(ind["htf_trend_up"] < 0.5).to_numpy()].any()
    assert base.exit is None and base.trail_abs is not None


def test_exit_rules_cover_c3() -> None:
    from TradeMindV2Strategy import exit_rules

    ind = FV.indicators(make_ohlcv(600, seed=4))
    for cfg in grid_v3():
        s = signals_v3(cfg, ind, "1h")
        assert exit_rules("C3_breakout", cfg.p) == (s.tp_r, s.hold)


def _path(closes: list[float]) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    c = np.array(closes, dtype=float)
    o = np.concatenate([[c[0]], c[:-1]])
    return o, np.maximum(o, c) * 1.001, np.minimum(o, c) * 0.999, c


def test_trailing_exit_semantics() -> None:
    # signal at bar 0, entry at open of bar 1 (=100). Closes rise to 110, then bar 6 closes at 104.9 < 110 - 5.
    closes = [100, 100, 104, 108, 110, 109, 104.9, 103, 103, 103]
    o, h, lo, c = _path(closes)
    n = len(c)
    sig = SignalsV3(np.zeros(n, bool), None, np.full(n, 0.2), None, 100, "t", np.full(n, 5.0))
    out = outcomes_v3(o, h, lo, c, sig, np.array([0]), CostModel(0.0, 0.0))
    assert out.reason[0] == 3 and out.exit_bar[0] == 7 and out.exit_raw[0] == o[7]
    # a trail that is never hit -> time exit; stop has priority within a bar
    sig2 = SignalsV3(np.zeros(n, bool), None, np.full(n, 0.2), None, 3, "t", np.full(n, 50.0))
    assert outcomes_v3(o, h, lo, c, sig2, np.array([0]), CostModel(0.0, 0.0)).reason[0] == 4
    sig3 = SignalsV3(np.zeros(n, bool), None, np.full(n, 0.03), None, 100, "t", np.full(n, 0.5))
    out3 = outcomes_v3(o, h, lo, c, sig3, np.array([0]), CostModel(0.0, 0.0))
    assert out3.reason[0] == 3 and out3.exit_bar[0] == 6  # bar 5 close 109 < 110 - 0.5 -> exit at bar 6 open


def test_outcomes_v3_without_trail_equals_v2() -> None:
    ind = FV.indicators(make_ohlcv(3000, seed=5))
    cfg = StrategyConfig("C_breakout", (("n", 20), ("vz_min", 0.5), ("stop_atr", 2.0)))
    s = signals(cfg, ind, "1h")
    bars = np.flatnonzero(s.entry & np.isfinite(s.stop))
    arr = [ind[k].to_numpy(float) for k in ("open", "high", "low", "close")]
    a = outcomes(*arr, s, bars, CostModel())
    b = outcomes_v3(*arr, SignalsV3(s.entry, s.exit, s.stop, s.tp_r, s.hold, s.exit_key, None), bars, CostModel())
    assert np.array_equal(a.exit_bar, b.exit_bar) and np.allclose(a.ret_net, b.ret_net)


def test_freqtrade_trailing_exit_matches_research_bar() -> None:
    """_trail_hit (production) fires first on exactly the closed bar where the research simulator exits."""
    from TradeMindV2Strategy import TradeMindV2Strategy

    raw = make_ohlcv(900, seed=21, tf_minutes=60)
    ind = FV.indicators(raw)
    n = len(ind)
    trail = (3.0 * ind["atr14"]).to_numpy(float)
    sig = SignalsV3(np.zeros(n, bool), None, np.full(n, 0.5), None, 100, "t", trail)  # wide stop: isolate trailing
    arr = [ind[k].to_numpy(float) for k in ("open", "high", "low", "close")]
    checked = 0
    for b in range(700, 860, 7):
        out = outcomes_v3(*arr, sig, np.array([b]), CostModel(0.0, 0.0))
        if out.reason[0] != 3:
            continue
        exit_bar = int(out.exit_bar[0])
        fake = SimpleNamespace(dp=SimpleNamespace(get_pair_dataframe=lambda pair, tf: raw))
        trade = SimpleNamespace(id=b, open_date_utc=raw["date"].iloc[b + 1].to_pydatetime())
        spec = SimpleNamespace(tf="1h")
        fired = None
        for j in range(b + 1, exit_bar + 1):
            now = raw["date"].iloc[j].to_pydatetime()  # decision at the open of bar j (bars < j are closed)
            if TradeMindV2Strategy._trail_hit(fake, "BTC/USDT", trade, spec, now):  # type: ignore[arg-type]
                fired = j
                break
        assert fired == exit_bar, (b, fired, exit_bar)
        checked += 1
    assert checked >= 3


def test_active_window_and_relative_momentum() -> None:
    from TradeMindV2Strategy import active_mask, relative_momentum_columns

    d = pd.Series(pd.date_range("2024-01-01", periods=8, freq="15min", tz="UTC"))
    m = active_mask(d, "15m", "2024-01-01T00:30:00Z", "2024-01-01T01:30:00Z")
    # entry time = candle date + 15m: rows 1..4 have entry times 00:30 .. 01:15
    assert list(np.flatnonzero(m)) == [1, 2, 3, 4]
    assert active_mask(d, "15m", None, None).all()
    f = pd.DataFrame({"date": pd.date_range("2024-01-01", periods=40, freq="1h", tz="UTC"),
                      "close": np.linspace(100, 140, 40)})
    other = pd.DataFrame({"date": f["date"], "close": np.linspace(100, 120, 40)})
    rm = relative_momentum_columns(f, other, "s")
    assert not rm["rm_s"].iloc[:30].any() and rm["rm_s"].iloc[30:].all()
    assert not relative_momentum_columns(f, None, "s")["rm_s"].any()  # fail closed


def test_frozen_hash_changes_with_every_behavioural_field() -> None:
    e = _exp_entry()
    h = e["frozen_hash"]
    for k, v in [("params", {"n": 20, "vz_min": 1.5, "stop_atr": 2.0}), ("allowed_regimes", ["bull"]),
                 ("relative_momentum", True), ("active_from", "2027-01-01"), ("version", "v2"), ("tf", "4h")]:
        e2 = copy.deepcopy(e)
        e2[k] = v
        assert frozen_hash(e2) != h, k


@pytest.mark.freqtrade
def test_experiment_account_trades_only_frozen_experiment_entries(tmp_path: Path) -> None:
    from test_decision_v2 import CFG_A, _run_v2_backtest

    exp = _exp_entry(id="ea", family="A_trend", tf="15m", params=CFG_A)
    reg = {"strategies": [exp]}
    assert _run_v2_backtest(tmp_path / "a", copy.deepcopy(reg), None) == []  # production bot ignores experiments
    trades = _run_v2_backtest(tmp_path / "b", copy.deepcopy(reg), None, extra_tm={"experiment_account": True})
    assert trades and {t["enter_tag"] for t in trades} == {"v2:ea"}
    bad = copy.deepcopy(exp)
    bad["params"] = {"ema": [10, 30], "adx_min": 20, "stop_atr": 2.0}
    assert _run_v2_backtest(tmp_path / "c", {"strategies": [bad]}, None, extra_tm={"experiment_account": True}) == []


# ----------------------------------------------------------------------------------------------- experiment status/API
def _fake_root(tmp: Path) -> Path:
    import shutil
    import sqlite3
    from datetime import UTC, datetime, timedelta

    from trademind import experiments as X
    from trademind.risk.state import RiskStateStore

    root = tmp / "root"
    shutil.copytree(ROOT / "config" / "experiments", root / "config" / "experiments")
    shutil.copy(ROOT / "config" / "prospective_v4.json", root / "config" / "prospective_v4.json")
    shutil.copy(ROOT / "config.paper.json", root / "config.paper.json")
    (root / "user_data" / "state" / "paper").mkdir(parents=True)
    now = datetime.now(UTC)
    start = now - timedelta(days=3)
    for d in (root / "config" / "experiments").glob("EXP_*"):
        X.record_start(root, d.name, start, f"c-{d.name}")
    sd = root / "user_data" / "state" / "experiments" / "EXP_BO1H_v1"
    sd.mkdir(parents=True)
    with sqlite3.connect(sd / "tradesv3.sqlite") as c:
        c.execute("CREATE TABLE trades (id INTEGER, pair TEXT, is_open INTEGER, enter_tag TEXT, exit_reason TEXT, open_date TEXT, "
                  "close_date TEXT, open_rate REAL, open_rate_requested REAL, close_rate REAL, close_rate_requested REAL, "
                  "amount REAL, stake_amount REAL, close_profit REAL, close_profit_abs REAL, fee_open_cost REAL, fee_close_cost REAL)")
        c.executemany("INSERT INTO trades VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", [
            (1, "BTC/USDT", 0, "v2:exp_bo1h", "trailing_exit", str(start), str(start + timedelta(hours=5)), 1.001, 1, 1, 1, 1, 10,
             0.05, 0.5, 0.01, 0.01),
            (2, "ETH/USDT", 0, "v2:exp_bo1h", "stop_loss", str(start), str(start + timedelta(hours=9)), 1, 1, 0.999, 1, 1, 10,
             -0.02, -0.2, 0.01, 0.01),
            (3, "BTC/USDT", 1, "v2:exp_bo1h", None, str(now), None, 1, 1, None, None, 1, 10, None, None, 0.01, None)])
    s = RiskStateStore(sd / "risk_state.sqlite")
    s.set("heartbeat", {"ts": now.isoformat(), "process_blocks": []}, now)
    t = start
    while t < now - timedelta(hours=10):  # 5-minute samples, then a 10 h outage up to now
        s.record_equity(t, 100.0, 0.0, 0.0, 0.0, 100.0, 0.0)
        t += timedelta(minutes=5)
    s.close()
    return root


def test_experiment_status_metrics_and_downtime(tmp_path: Path) -> None:
    from trademind import experiments as X

    root = _fake_root(tmp_path)
    e = X.account_status(root, "EXP_BO1H_v1")
    assert e["closed_trades"] == 2 and len(e["open_positions"]) == 1 and e["wins"] == 1 and e["losses"] == 1
    # V4: two trades are too few for a win rate / profit factor -> unavailable with a reason, never a number
    assert e["win_rate"] is None and e["profit_factor"] is None and "needs >= 10" in e["unavailable"]["profit_factor"]
    assert e["realized_usdt"] == pytest.approx(0.3)
    # total equity keeps the 1% Freqtrade reserve (not a loss): 100 + 0.3 realized; tradable basis is the risk-engine view
    assert e["reserved_usdt"] == pytest.approx(1.0) and e["equity"] == pytest.approx(100.3)
    assert e["available_usdt"] == pytest.approx(100 + 0.3 - 10 - 1.0)
    assert e["execution_quality"]["entry_slippage_bp_mean"] == pytest.approx(10 / 3)  # 10 bp on 1 of 3 entries (incl. open)
    assert e["config_intact"] and 9.5 < e["downtime_hours"] < 10.5 and e["validation_status"] == "COLLECTING"
    assert e["next_checkpoint"]["id"] == "initial_90d" and e["confirmatory_trades"] == 420
    assert e["evidence"] == "experimental paper" and e["counts_as_production_validation"] is False
    other = X.account_status(root, "EXP_BO4H_v1")
    assert other["closed_trades"] == 0 and other["profit_factor"] is None and other["win_rate"] is None  # undefined, not 0
    assert not X.record_start(root, "EXP_BO1H_v1", datetime_now(), "again")  # start times are never moved
    # editing a frozen config is detected
    reg = root / "config" / "experiments" / "EXP_BO1H_v1" / "registry.json"
    reg.write_text(reg.read_text().replace('"n": 55', '"n": 20'))
    assert not X.account_status(root, "EXP_BO1H_v1")["config_intact"]
    # a corrupt manifest keeps the account visible (and not intact) instead of silently dropping it from monitoring
    (root / "config" / "experiments" / "EXP_BO4H_v1" / "MANIFEST.json").write_text("{not json")
    ids = [e["experiment_id"] for e in X.summary(root)["experiments"]]
    bad = X.account_status(root, "EXP_BO4H_v1")
    assert "EXP_BO4H_v1" in ids and not bad["config_intact"] and bad["errors"][0].startswith("manifest unreadable")


def datetime_now():  # type: ignore[no-untyped-def]
    from datetime import UTC, datetime

    return datetime.now(UTC)


def test_v3_api_endpoints_are_authenticated_read_only_and_labelled(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    from trademind.api.app import ApiSettings, create_app

    root = _fake_root(tmp_path)
    tok = "t" * 40
    st = ApiSettings(mode="paper", state_dir=root / "user_data" / "state" / "paper", models_dir=tmp_path / "m",
                     log_file=tmp_path / "x.log", risk_config_path=ROOT / "config" / "risk.example.json", api_token=tok,
                     freqtrade_url="http://127.0.0.1:9", static_dir=None)
    c = TestClient(create_app(st))
    h = {"Authorization": f"Bearer {tok}"}
    for path in ("/api/v3/experiments", "/api/v3/comparison"):
        assert c.get(path).status_code == 401
        for m in ("post", "put", "patch", "delete"):
            assert getattr(c, m)(path, headers=h).status_code in (404, 405)
    ex = c.get("/api/v3/experiments", headers=h).json()
    assert {e["experiment_id"] for e in ex["experiments"]} == {"EXP_BO1H_v1", "EXP_BO4H_v1", "EXP_MOM4H_v1", "EXP_ADAPT4H_v1", "EXP_BO4H_V3_v1"}
    cmp_ = c.get("/api/v3/comparison", headers=h).json()
    assert set(cmp_["labels"]) == {"historical_backtest", "locked_holdout", "experimental_shadow", "experimental_paper",
                                   "approved_prospective_paper", "exchange_testnet", "real_money"}
    assert all(not k.startswith("_") for e in ex["experiments"] for k in e)  # internal fields never leave the API
    row = next(r for r in cmp_["rows"] if r["candidate"] == "C_breakout@1h")
    assert row["exchange_testnet"]["available"] is False  # no testnet run yet -> unavailable, never assumed
    assert row["experimental_paper"]["closed_trades"] == 2 and row["real_money"]["available"] is False
    assert row["locked_holdout"]["status"].startswith("SEALED") and row["approved_prospective_paper"]["available"] is False
