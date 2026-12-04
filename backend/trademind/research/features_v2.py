"""Bounded, causal feature set for V2 and the indicators used by the strategy families.

Causality contract (tested): the value at row t uses only candles whose CLOSE is <= the close of
candle t. Higher-timeframe and BTC-context features are merged with `causal_merge`, which only
exposes a higher-timeframe candle after it has closed.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from trademind import features as F

TF_MINUTES = {"5m": 5, "15m": 15, "1h": 60, "4h": 240, "1d": 1440, "1w": 10080}
HIGHER_TF = {"5m": "15m", "15m": "1h", "1h": "4h", "4h": "1d", "1d": "1w"}

FEATURE_GROUPS: dict[str, list[str]] = {
    "returns": ["ret_1", "ret_4", "ret_16", "ret_48", "roc_12"],
    "trend": ["close_ema20", "close_ema50", "close_ema200", "ema20_50", "close_sma50", "ema50_slope_10",
              "adx_14", "di_diff", "macd_hist"],
    "oscillators": ["rsi_14", "stochrsi_14", "bb_pos_20", "donchian_pos_20"],
    "volatility": ["atr_pct_14", "bb_width_20", "rvol_24", "rvol_ratio"],
    "volume": ["vol_z_50", "vol_chg_4"],
    "structure": ["dist_high_100", "dist_low_100", "mom_persist_24"],
    "htf": ["htf_close_ema50", "htf_ret_4", "htf_adx"],
    "btc": ["btc_ret_16", "btc_close_ema200"],
}
ALL_FEATURES = [f for g in FEATURE_GROUPS.values() for f in g]


def adx(df: pd.DataFrame, n: int = 14) -> pd.DataFrame:
    high, low = df["high"], df["low"]
    up, down = high.diff(), -low.diff()
    plus_dm = pd.Series(np.where((up > down) & (up > 0), up, 0.0), index=df.index)
    minus_dm = pd.Series(np.where((down > up) & (down > 0), down, 0.0), index=df.index)
    atr_ = F.true_range(df).ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean()
    pdi = 100 * plus_dm.ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean() / atr_
    mdi = 100 * minus_dm.ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean() / atr_
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0.0, np.nan)
    return pd.DataFrame({"adx": dx.ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean(), "pdi": pdi, "mdi": mdi})


def indicators(df: pd.DataFrame) -> pd.DataFrame:
    """All indicator columns needed by strategy families and features (causal)."""
    out = df[["date", "open", "high", "low", "close", "volume"]].copy().reset_index(drop=True)
    c, v = out["close"], out["volume"]
    for p in (10, 20, 30, 50, 200):
        out[f"ema{p}"] = F.ema(c, p)
    out["sma50"] = c.rolling(50, min_periods=50).mean()
    a = adx(out, 14)
    out["adx14"], out["pdi"], out["mdi"] = a["adx"], a["pdi"], a["mdi"]
    out["atr14"] = F.atr(out, 14)
    out["atr50"] = F.atr(out, 50)
    out["atr_pct"] = out["atr14"] / c
    out["rsi14"] = F.rsi(c, 14)
    for s in (2.0, 2.5):
        bb = F.bollinger(c, 20, s)
        out[f"bb_low_{s}"], out[f"bb_up_{s}"] = bb["bb_lower"], bb["bb_upper"]
    out["bb_mid"] = c.rolling(20, min_periods=20).mean()
    for n in (10, 20, 27, 55):
        # Donchian levels from PREVIOUS n bars (shift(1)) so a breakout compares close to prior range.
        out[f"dc_high_{n}"] = out["high"].shift(1).rolling(n, min_periods=n).max()
        out[f"dc_low_{n}"] = out["low"].shift(1).rolling(n, min_periods=n).min()
    lv = np.log1p(v)
    out["vol_z"] = (lv - lv.rolling(50, min_periods=50).mean()) / lv.rolling(50, min_periods=50).std(ddof=0)
    lr = np.log(c / c.shift(1))
    out["logret"] = lr
    for n in (12, 48):
        out[f"roc{n}"] = np.log(c / c.shift(n))
        out[f"roc{n}_z"] = out[f"roc{n}"] / (lr.rolling(200, min_periods=100).std(ddof=0) * np.sqrt(n))
    out["mom_persist_24"] = (lr > 0).astype(float).rolling(24, min_periods=24).mean()
    return out


def feature_frame(ind: pd.DataFrame) -> pd.DataFrame:
    """Scale-free model features from `indicators` output (same row order)."""
    c = ind["close"]
    lr = ind["logret"]
    m = F.macd(c)
    f = pd.DataFrame(index=ind.index)
    f["ret_1"] = lr
    f["ret_4"] = np.log(c / c.shift(4))
    f["ret_16"] = np.log(c / c.shift(16))
    f["ret_48"] = np.log(c / c.shift(48))
    f["roc_12"] = ind["roc12"]
    f["close_ema20"] = c / ind["ema20"] - 1
    f["close_ema50"] = c / ind["ema50"] - 1
    f["close_ema200"] = c / ind["ema200"] - 1
    f["ema20_50"] = ind["ema20"] / ind["ema50"] - 1
    f["close_sma50"] = c / ind["sma50"] - 1
    f["ema50_slope_10"] = ind["ema50"] / ind["ema50"].shift(10) - 1
    f["adx_14"] = ind["adx14"]
    f["di_diff"] = (ind["pdi"] - ind["mdi"]) / 100
    f["macd_hist"] = m["macdhist"] / c
    f["rsi_14"] = ind["rsi14"]
    r = ind["rsi14"]
    f["stochrsi_14"] = (r - r.rolling(14, min_periods=14).min()) / (
        r.rolling(14, min_periods=14).max() - r.rolling(14, min_periods=14).min()).replace(0.0, np.nan)
    bb = F.bollinger(c, 20, 2.0)
    f["bb_pos_20"] = bb["bb_pos"]
    f["bb_width_20"] = bb["bb_width"]
    f["donchian_pos_20"] = (c - ind["dc_low_20"]) / (ind["dc_high_20"] - ind["dc_low_20"]).replace(0.0, np.nan)
    f["atr_pct_14"] = ind["atr_pct"]
    f["rvol_24"] = lr.rolling(24, min_periods=24).std(ddof=0)
    f["rvol_ratio"] = f["rvol_24"] / lr.rolling(96, min_periods=96).std(ddof=0)
    f["vol_z_50"] = ind["vol_z"]
    f["vol_chg_4"] = np.log1p(ind["volume"]) - np.log1p(ind["volume"].shift(4))
    f["dist_high_100"] = c / ind["high"].rolling(100, min_periods=100).max() - 1
    f["dist_low_100"] = c / ind["low"].rolling(100, min_periods=100).min() - 1
    f["mom_persist_24"] = ind["mom_persist_24"]
    return f.replace([np.inf, -np.inf], np.nan)


def resample_weekly(daily: pd.DataFrame) -> pd.DataFrame:
    d = daily.set_index("date")
    w = d.resample("W-MON", label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}).dropna()
    return w.reset_index()


def causal_merge(base: pd.DataFrame, base_tf: str, other: pd.DataFrame, other_tf: str,
                 cols: list[str], prefix: str) -> pd.DataFrame:
    """Attach `cols` of `other` to `base` using only `other` candles CLOSED by the close of each base candle."""
    b = pd.DataFrame({"_decision": base["date"] + pd.Timedelta(minutes=TF_MINUTES[base_tf]), "_i": base.index})
    o = other[["date", *cols]].copy()
    o["_avail"] = o["date"] + pd.Timedelta(minutes=TF_MINUTES[other_tf])
    o = o.drop(columns=["date"]).sort_values("_avail")
    m = pd.merge_asof(b.sort_values("_decision"), o, left_on="_decision", right_on="_avail", direction="backward")
    m = m.set_index("_i").sort_index()
    return pd.DataFrame({f"{prefix}{c}": m[c].to_numpy() for c in cols}, index=base.index)


def htf_features(htf_ind: pd.DataFrame) -> pd.DataFrame:
    c = htf_ind["close"]
    return pd.DataFrame({
        "date": htf_ind["date"],
        "close_ema50": c / htf_ind["ema50"] - 1,
        "ret_4": np.log(c / c.shift(4)),
        "adx": htf_ind["adx14"],
        "trend_up": (c > htf_ind["ema50"]).astype(float).where(htf_ind["ema50"].notna()),
    })
