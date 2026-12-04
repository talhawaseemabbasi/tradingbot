#!/usr/bin/env python3
"""V6 cross-market evaluation of the FROZEN BO_V3@4h rule - protocol config/cross_market_v6.json (pre-registered a54bf77).

Stages (checkpointed; each writes its output and can be re-run safely):
  download     public data.binance.vision monthly klines, months 2018-01..2025-05 ONLY (no holdout-period candle is fetched)
  eligibility  coverage + liquidity per candidate (no strategy computation) -> reports/research_v6/eligibility.json
  research     ONE run of the frozen rule (research simulator) on eligible assets -> reports/research_v6/research.json
  report       CROSS_MARKET_RESULTS.json + CROSS_MARKET_VALIDATION.md (adds the Freqtrade path if present)

  PYTHONPATH=backend .venv/bin/python scripts/v6_cross_market.py download|eligibility|research|report
"""

from __future__ import annotations

import io
import json
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

PROTO = json.loads((ROOT / "config" / "cross_market_v6.json").read_text())
DATA = ROOT / "user_data" / "data_xmarket" / "binance"
RAW = ROOT / "user_data" / "data_xmarket" / "raw"
OUT = ROOT / "reports" / "research_v6"
START, END = PROTO["window"]["start"], PROTO["window"]["end_exclusive"]
MONTHS = pd.period_range("2018-01", "2025-05", freq="M")
URL = "https://data.binance.vision/data/spot/monthly/klines/{s}/{tf}/{s}-{tf}-{y}-{m:02d}.zip"
COLS = ["open_time", "open", "high", "low", "close", "volume", "close_time", "quote_volume", "trades", "tb_base", "tb_quote", "ignore"]


def pair_of(asset: str) -> str:
    return f"{asset}/USDT"


def fetch_month(sym: str, tf: str, p: pd.Period) -> tuple[str, int]:
    dst = RAW / sym / tf / f"{p.year}-{p.month:02d}.csv"
    if dst.exists() or (dst.with_suffix(".missing")).exists():
        return str(dst), 0
    dst.parent.mkdir(parents=True, exist_ok=True)
    r = requests.get(URL.format(s=sym, tf=tf, y=p.year, m=p.month), timeout=60)
    if r.status_code == 404:
        dst.with_suffix(".missing").touch()
        return str(dst), 404
    r.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        dst.write_bytes(z.read(z.namelist()[0]))
    return str(dst), 200


def build_feather(sym: str, asset: str, tf: str) -> int:
    frames = []
    for f in sorted((RAW / sym / tf).glob("*.csv")):
        d = pd.read_csv(f, header=None, names=COLS)
        if not str(d.iloc[0, 0]).isdigit():  # some files carry a header row
            d = d.iloc[1:]
        t = pd.to_numeric(d["open_time"])
        t = np.where(t > 1e14, t // 1000, t)  # Binance switched to microseconds in 2025
        frames.append(pd.DataFrame({"date": pd.to_datetime(t, unit="ms", utc=True),
                                    **{c: pd.to_numeric(d[c]) for c in ("open", "high", "low", "close", "volume", "quote_volume")}}))
    if not frames:
        return 0
    df = pd.concat(frames).sort_values("date").drop_duplicates("date")
    df = df[df["date"] < pd.Timestamp(END, tz="UTC")].reset_index(drop=True)  # belt and braces: nothing >= window end
    DATA.mkdir(parents=True, exist_ok=True)
    df.to_feather(DATA / f"{asset}_USDT-{tf}.feather")
    return len(df)


def cmd_download() -> None:
    syms = PROTO["universe"]["binance_symbol"]
    jobs = [(s, tf, p) for s in syms.values() for tf in ("4h", "1d") for p in MONTHS]
    with ThreadPoolExecutor(8) as pool:
        codes = list(pool.map(lambda a: fetch_month(*a)[1], jobs))
    print(f"months fetched: {sum(c == 200 for c in codes)}, not listed (404): {sum(c == 404 for c in codes)}, cached: {sum(c == 0 for c in codes)}")
    for asset, sym in syms.items():
        print(asset, {tf: build_feather(sym, asset, tf) for tf in ("4h", "1d")})
    src = ROOT / "user_data" / "data" / "binance"
    for tf in ("4h", "1d"):  # BTC context (truncated at the window end by the engine and here)
        b = pd.read_feather(src / f"BTC_USDT-{tf}.feather")
        b = b[pd.to_datetime(b["date"], utc=True) < pd.Timestamp(END, tz="UTC")].reset_index(drop=True)
        b.to_feather(DATA / f"BTC_USDT-{tf}.feather")


def cmd_eligibility() -> dict[str, Any]:
    res: dict[str, Any] = {"generated_at": datetime.now(UTC).isoformat(timespec="seconds"), "assets": {}}
    w0, w1 = pd.Timestamp(START, tz="UTC"), pd.Timestamp(END, tz="UTC")
    for asset in PROTO["universe"]["candidates"]:
        f4, f1 = DATA / f"{asset}_USDT-4h.feather", DATA / f"{asset}_USDT-1d.feather"
        if not f4.exists():
            res["assets"][asset] = {"eligible": False, "reason": "no Binance USDT data"}
            continue
        d = pd.read_feather(f4)
        d = d[(d["date"] >= w0) & (d["date"] < w1)]
        gaps = d["date"].diff().dt.total_seconds().fillna(0) / 86400
        seg = (gaps > 7).cumsum()
        longest = d.groupby(seg)["date"].agg(lambda x: (x.max() - x.min()).days).max() if len(d) else 0
        dd = pd.read_feather(f1)
        dd = dd[(dd["date"] >= w0) & (dd["date"] < w1)]
        med_qv = float(dd["quote_volume"].median()) if len(dd) else 0.0
        months = longest / 30.4375
        ok = months >= 36 and med_qv >= 5_000_000
        res["assets"][asset] = {"eligible": bool(ok), "first": str(d["date"].min()) if len(d) else None,
                                "last": str(d["date"].max()) if len(d) else None, "longest_continuous_months": round(months, 1),
                                "median_daily_quote_volume_usdt": round(med_qv), "gaps_over_7d": int((gaps > 7).sum()),
                                "reason": None if ok else ("< 36 months of continuous data" if months < 36 else "median daily volume < 5M USDT")}
    res["eligible"] = [a for a, v in res["assets"].items() if v["eligible"]]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "eligibility.json").write_text(json.dumps(res, indent=2) + "\n")
    return res


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "download":
        cmd_download()
    elif cmd == "eligibility":
        print(json.dumps(cmd_eligibility(), indent=1))
    else:
        raise SystemExit(__doc__)
