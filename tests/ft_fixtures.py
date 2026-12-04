"""Offline Freqtrade fixtures: synthetic OHLCV feather files + static markets (no network)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from typing import Any
from unittest.mock import patch

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PAIRS = ["BTC/USDT", "ETH/USDT"]


def market(symbol: str, price_prec: float) -> dict[str, Any]:
    base, quote = symbol.split("/")
    return {
        "id": symbol.replace("/", ""), "symbol": symbol, "base": base, "quote": quote, "baseId": base,
        "quoteId": quote, "settle": None, "settleId": None, "type": "spot", "spot": True, "margin": False,
        "swap": False, "future": False, "option": False, "active": True, "contract": False, "linear": None,
        "inverse": None, "taker": 0.001, "maker": 0.001, "contractSize": None, "expiry": None,
        "expiryDatetime": None, "strike": None, "optionType": None,
        "precision": {"amount": 1e-05 if base == "BTC" else 1e-04, "price": price_prec, "cost": None, "base": None, "quote": None},
        "limits": {"amount": {"min": 1e-05, "max": 9000.0}, "price": {"min": 0.01, "max": 1e7},
                   "cost": {"min": 5.0, "max": None}, "leverage": {"min": None, "max": None}},
        "created": None, "info": {},
    }


MARKETS = {"BTC/USDT": market("BTC/USDT", 0.01), "ETH/USDT": market("ETH/USDT", 0.01)}


def synthetic_ohlcv(n: int, start: str, seed: int, base_price: float) -> pd.DataFrame:
    """15m candles with persistent drift regimes (a planted, learnable signal) + noise."""
    rng = np.random.default_rng(seed)
    regime = np.zeros(n)
    state, i = 1.0, 0
    while i < n:
        length = int(rng.integers(30, 120))
        regime[i:i + length] = state * 0.0025
        state = -state
        i += length
    rets = regime + rng.normal(0, 0.003, n)
    close = base_price * np.exp(np.cumsum(rets))
    open_ = np.concatenate([[base_price], close[:-1]])
    high = np.maximum(open_, close) * (1 + np.abs(rng.normal(0, 0.0015, n)))
    low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, 0.0015, n)))
    dates = pd.date_range(start, periods=n, freq="15min", tz="UTC")
    return pd.DataFrame({"date": dates, "open": open_, "high": high, "low": low, "close": close,
                         "volume": rng.uniform(50, 150, n)})


def resample(df: pd.DataFrame, rule: str) -> pd.DataFrame:
    r = df.set_index("date").resample(rule, label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}).dropna()
    return r.reset_index()


def write_data(datadir: Path, days: int = 200, start: str = "2023-11-01") -> None:
    ex_dir = datadir / "binance"
    ex_dir.mkdir(parents=True, exist_ok=True)
    for i, (pair, px) in enumerate(zip(PAIRS, (40_000.0, 2_000.0), strict=True)):
        df = synthetic_ohlcv(days * 96, start, seed=10 + i, base_price=px)
        stem = pair.replace("/", "_")
        df.to_feather(ex_dir / f"{stem}-15m.feather")
        resample(df, "1h").to_feather(ex_dir / f"{stem}-1h.feather")
        resample(df, "4h").to_feather(ex_dir / f"{stem}-4h.feather")
        resample(df, "1D").to_feather(ex_dir / f"{stem}-1d.feather")


def _fake_reload(self: Any, force: bool = False, *, load_leverage_tiers: bool = True) -> None:
    from freqtrade.util.datetime_helpers import dt_ts

    self._markets = deepcopy(MARKETS)
    self._api.set_markets(deepcopy(MARKETS))
    self._api_async.set_markets(deepcopy(MARKETS))
    self._last_markets_refresh = dt_ts()


@contextmanager
def offline_exchange() -> Iterator[None]:
    ex = "freqtrade.exchange.exchange.Exchange"
    with patch(f"{ex}.reload_markets", _fake_reload), \
         patch(f"{ex}._load_async_markets", lambda *a, **k: None), \
         patch(f"{ex}.get_fee", lambda *a, **k: 0.001):
        yield


def backtest_config(tmp: Path, strategy: str, timerange: str, freqai: bool, extra_tm: dict | None = None) -> dict:
    cfg = json.loads((ROOT / "config.paper.json").read_text())
    cfg["trademind"]["risk_config"] = str(ROOT / "config" / "risk.example.json")
    cfg["trademind"]["state_dir"] = str(tmp / "state" / "paper")
    cfg["trademind"]["backtest_state_dir"] = str(tmp / "state" / "backtest")
    cfg["trademind"]["strategy"]["use_trend_filter"] = False
    cfg["trademind"].update(extra_tm or {})
    cfg["freqai"]["enabled"] = freqai
    cfg["freqai"]["identifier"] = "test-e2e"
    cfg["db_url"] = "sqlite://"
    cfg["api_server"].update(enabled=False, jwt_secret_key="test-only-not-a-secret-" + "x" * 16,
                             ws_token="test-only", username="test", password="test-only")
    (tmp / "ud").mkdir(parents=True, exist_ok=True)
    (tmp / "results").mkdir(parents=True, exist_ok=True)  # must exist or Freqtrade treats it as a prefix
    path = tmp / f"cfg-{strategy}.json"
    path.write_text(json.dumps(cfg))
    return {"config": [str(path)], "strategy": strategy, "timerange": timerange, "fee": 0.0015,
            "datadir": str(tmp / "data" / "binance"), "user_data_dir": str(tmp / "ud"),
            "strategy_path": str(ROOT / "user_data" / "strategies"),
            "freqaimodel_path": str(ROOT / "user_data" / "freqaimodels"),
            "export": "trades", "exportdirectory": str(tmp / "results"), "cache": "none",
            "enable_protections": True}
