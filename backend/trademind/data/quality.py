"""Independent OHLCV data-quality checks and a reproducible data manifest.

Freqtrade (via CCXT) handles pagination, rate limiting and retries during download. This module
re-checks what landed on disk so research never silently runs on broken data.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

TIMEFRAME_SECONDS = {
    "1m": 60, "3m": 180, "5m": 300, "15m": 900, "30m": 1800,
    "1h": 3600, "2h": 7200, "4h": 14400, "6h": 21600, "8h": 28800, "12h": 43200, "1d": 86400,
}


def tf_seconds(timeframe: str) -> int:
    try:
        return TIMEFRAME_SECONDS[timeframe]
    except KeyError as exc:
        raise ValueError(f"unsupported timeframe {timeframe}") from exc


@dataclass
class QualityReport:
    pair: str
    timeframe: str
    rows: int
    first: str | None
    last: str | None
    ok: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    duplicates: int = 0
    misaligned: int = 0
    missing_candles: int = 0
    gap_ranges: list[tuple[str, str, int]] = field(default_factory=list)
    largest_gap_candles: int = 0
    ohlc_violations: int = 0
    nan_rows: int = 0
    zero_volume: int = 0
    incomplete_last: bool = False
    stale_seconds: float | None = None
    coverage_frac: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def check_ohlcv(
    df: pd.DataFrame,
    timeframe: str,
    pair: str = "",
    now: datetime | None = None,
    max_stale_candles: float = 2.0,
    expected_start: datetime | None = None,
    expected_end: datetime | None = None,
) -> QualityReport:
    tf = tf_seconds(timeframe)
    rep = QualityReport(pair=pair, timeframe=timeframe, rows=len(df), first=None, last=None, ok=True)
    required = {"date", "open", "high", "low", "close", "volume"}
    missing_cols = required - set(df.columns)
    if missing_cols:
        rep.errors.append(f"missing columns {sorted(missing_cols)}")
        rep.ok = False
        return rep
    if df.empty:
        rep.errors.append("empty dataset")
        rep.ok = False
        return rep

    dates = pd.to_datetime(df["date"])
    if dates.dt.tz is None:
        rep.errors.append("timestamps are timezone-naive (expected UTC)")
        dates = dates.dt.tz_localize("UTC")
    elif str(dates.dt.tz) not in ("UTC", "utc"):
        rep.warnings.append(f"timestamps in {dates.dt.tz}; converted to UTC")
        dates = dates.dt.tz_convert("UTC")

    rep.first = dates.iloc[0].isoformat()
    rep.last = dates.iloc[-1].isoformat()

    if not dates.is_monotonic_increasing:
        rep.errors.append("timestamps not sorted ascending")
    rep.duplicates = int(dates.duplicated().sum())
    if rep.duplicates:
        rep.errors.append(f"{rep.duplicates} duplicate timestamps")

    # Resolution-agnostic (pandas 3 may store ms or us precision): seconds since the UNIX epoch.
    epoch_s = (dates - pd.Timestamp(0, tz="UTC")) // pd.Timedelta(seconds=1)
    rep.misaligned = int((epoch_s % tf != 0).sum())
    if rep.misaligned:
        rep.errors.append(f"{rep.misaligned} timestamps not aligned to {timeframe} UTC boundaries")

    uniq = np.unique(epoch_s.to_numpy())
    if len(uniq) > 1:
        diffs = np.diff(uniq) // tf
        gaps = np.where(diffs > 1)[0]
        rep.missing_candles = int((diffs[gaps] - 1).sum())
        rep.largest_gap_candles = int((diffs[gaps] - 1).max()) if len(gaps) else 0
        for g in gaps[:25]:
            start = datetime.fromtimestamp(int(uniq[g]) + tf, UTC).isoformat()
            end = datetime.fromtimestamp(int(uniq[g + 1]) - tf, UTC).isoformat()
            rep.gap_ranges.append((start, end, int(diffs[g] - 1)))
        if rep.missing_candles:
            rep.warnings.append(
                f"{rep.missing_candles} missing candles in {len(gaps)} gaps "
                f"(largest {rep.largest_gap_candles}); exchange outages are real and are NOT filled"
            )
    span_start = expected_start or dates.iloc[0].to_pydatetime()
    span_end = expected_end or dates.iloc[-1].to_pydatetime()
    expected_n = int((span_end - span_start).total_seconds() // tf) + 1
    rep.coverage_frac = float(min(1.0, len(uniq) / expected_n)) if expected_n > 0 else 0.0

    ohlc = df[["open", "high", "low", "close", "volume"]].astype(float)
    rep.nan_rows = int(ohlc.isna().any(axis=1).sum())
    if rep.nan_rows:
        rep.errors.append(f"{rep.nan_rows} rows with NaN OHLCV")
    bad = (
        (ohlc["high"] < ohlc[["open", "close", "low"]].max(axis=1))
        | (ohlc["low"] > ohlc[["open", "close"]].min(axis=1))
        | (ohlc[["open", "high", "low", "close"]] <= 0).any(axis=1)
        | (ohlc["volume"] < 0)
    )
    rep.ohlc_violations = int(bad.sum())
    if rep.ohlc_violations:
        rep.errors.append(f"{rep.ohlc_violations} rows violate OHLC invariants")
    rep.zero_volume = int((ohlc["volume"] == 0).sum())
    if rep.zero_volume:
        rep.warnings.append(f"{rep.zero_volume} zero-volume candles")

    now = now or datetime.now(UTC)
    last_close = dates.iloc[-1].to_pydatetime().timestamp() + tf
    if last_close > now.timestamp():
        rep.incomplete_last = True
        rep.errors.append("last candle is incomplete (closes in the future); drop it before use")
    rep.stale_seconds = max(0.0, now.timestamp() - last_close)
    if rep.stale_seconds > max_stale_candles * tf:
        rep.warnings.append(f"data stale by {rep.stale_seconds / 3600:.1f}h (fine for research, not for trading)")

    rep.ok = not rep.errors
    return rep


def drop_incomplete_last_candle(df: pd.DataFrame, timeframe: str, now: datetime) -> pd.DataFrame:
    if df.empty:
        return df
    tf = tf_seconds(timeframe)
    last_close = pd.Timestamp(df["date"].iloc[-1]).timestamp() + tf
    return df.iloc[:-1] if last_close > now.timestamp() else df


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_data_filename(name: str) -> tuple[str, str] | None:
    """Freqtrade naming: BTC_USDT-15m.feather -> ("BTC/USDT", "15m")."""
    stem = name.rsplit(".", 1)[0]
    if "-" not in stem:
        return None
    pair_part, tf = stem.rsplit("-", 1)
    if tf not in TIMEFRAME_SECONDS:
        return None
    if "_" not in pair_part:
        return None
    base, quote = pair_part.split("_", 1)
    return f"{base}/{quote}", tf


def load_ohlcv_file(path: Path) -> pd.DataFrame:
    if path.suffix == ".feather":
        df = pd.read_feather(path)
    elif path.suffix == ".parquet":
        df = pd.read_parquet(path)
    elif path.suffix == ".json":
        raw = json.loads(path.read_text())
        df = pd.DataFrame(raw, columns=["date", "open", "high", "low", "close", "volume"])
        df["date"] = pd.to_datetime(df["date"], unit="ms", utc=True)
    else:
        raise ValueError(f"unsupported data format {path.suffix}")
    return df


def build_manifest(
    data_dir: Path, exchange: str, pairs: list[str], timeframes: list[str],
    expected_start: datetime | None, now: datetime, extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    entries = []
    all_ok = True
    for pair in pairs:
        for tf in timeframes:
            fname = f"{pair.replace('/', '_')}-{tf}"
            candidates = [p for p in data_dir.glob(f"{fname}.*") if p.suffix in (".feather", ".parquet", ".json")]
            if not candidates:
                entries.append({"pair": pair, "timeframe": tf, "present": False, "ok": False,
                                "errors": ["file missing"]})
                all_ok = False
                continue
            path = candidates[0]
            df = load_ohlcv_file(path)
            rep = check_ohlcv(df, tf, pair=pair, now=now, expected_start=expected_start)
            all_ok &= rep.ok
            entries.append({
                "pair": pair, "timeframe": tf, "present": True, "path": str(path),
                "sha256": sha256_file(path), "bytes": path.stat().st_size, **rep.to_dict(),
            })
    return {
        "generated_at": now.isoformat(),
        "exchange": exchange,
        "data_dir": str(data_dir),
        "all_ok": all_ok,
        "files": entries,
        **(extra or {}),
    }
