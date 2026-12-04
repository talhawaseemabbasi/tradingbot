#!/usr/bin/env python3
"""Download public OHLCV via Freqtrade (CCXT) and verify it independently.

Freqtrade/CCXT handle pagination, exchange rate limits and transient-error retries. This wrapper adds
an outer retry with exponential backoff, then runs TradeMind's own quality checks (duplicates, gaps,
UTC alignment, incomplete/stale candles, OHLC sanity) and writes a reproducible manifest with file
hashes to reports/data_manifest.json. Public market data only - no API keys are used.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from trademind.data.quality import build_manifest  # noqa: E402


def run_with_backoff(cmd: list[str], attempts: int = 4, base_delay: float = 10.0) -> None:
    for i in range(attempts):
        print("$", " ".join(cmd), flush=True)
        rc = subprocess.call(cmd, cwd=ROOT)
        if rc == 0:
            return
        if i == attempts - 1:
            raise SystemExit(f"download failed after {attempts} attempts (exit {rc})")
        delay = base_delay * 2**i
        print(f"download attempt {i + 1} failed (exit {rc}); retrying in {delay:.0f}s", flush=True)
        time.sleep(delay)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.paper.json")
    ap.add_argument("--research", default="config/research.json")
    ap.add_argument("--start", help="YYYYMMDD (default: research data_start)")
    ap.add_argument("--end", help="YYYYMMDD (default: open-ended, up to now)")
    ap.add_argument("--check-only", action="store_true")
    ap.add_argument("--timeframes", nargs="*", help="override research timeframes")
    ap.add_argument("--prepend", action="store_true",
                    help="first extend existing files backwards to --start (Freqtrade --prepend), then append to now")
    ap.add_argument("--freqtrade", default="freqtrade")
    args = ap.parse_args()

    research = json.loads((ROOT / args.research).read_text())
    start = args.start or research["data_start"]
    timerange = f"{start}-{args.end or ''}"
    pairs, tfs = research["pairs"], (args.timeframes or research["timeframes"])
    if not args.check_only:
        base = [args.freqtrade, "download-data", "--config", args.config, "--timerange", timerange,
                "--pairs", *pairs, "--timeframes", *tfs, "--data-format-ohlcv", "feather"]
        if args.prepend:
            run_with_backoff([*base, "--prepend"])
        run_with_backoff(base)  # append through the latest fully closed candle (Freqtrade drops the open candle)

    exchange = research["exchange"]
    data_dir = ROOT / "user_data" / "data" / exchange
    now = datetime.now(UTC)
    expected_start = datetime.strptime(start, "%Y%m%d").replace(tzinfo=UTC)
    import freqtrade

    manifest = build_manifest(
        data_dir, exchange, pairs, tfs, expected_start, now,
        extra={"timerange_requested": timerange, "freqtrade_version": freqtrade.__version__,
               "source": "public OHLCV via Freqtrade download-data (CCXT)"},
    )
    out = ROOT / "reports" / "data_manifest.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, indent=2, default=str))

    print(f"\nData quality ({exchange}) -> {out.relative_to(ROOT)}")
    for f in manifest["files"]:
        if not f.get("present"):
            print(f"  MISSING {f['pair']} {f['timeframe']}")
            continue
        flag = "OK " if f["ok"] else "ERR"
        print(f"  {flag} {f['pair']:<9} {f['timeframe']:<4} rows={f['rows']:>7} {f['first'][:16]} -> {f['last'][:16]} "
              f"coverage={f['coverage_frac']:.4f} missing={f['missing_candles']} dup={f['duplicates']} "
              f"stale_h={(f['stale_seconds'] or 0) / 3600:.1f}")
        for e in f["errors"]:
            print(f"      error: {e}")
        for w in f["warnings"]:
            print(f"      warn:  {w}")
    return 0 if manifest["all_ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
