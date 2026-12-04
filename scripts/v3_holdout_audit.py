#!/usr/bin/env python3
"""V3 Phase 7 - locked-holdout boundary audit (read-only). Output: reports/research_v3/holdout_audit.json

Checks
1. Development OHLCV (date < 2025-06-01) is byte-for-byte unchanged since V2 (hashes in dev_data_hashes.json).
2. Research markets built for V3 end before the holdout start (truncation happens before any indicator).
3. Every cached V2/V3 research trade enters AND exits before the holdout start.
4. V3 Freqtrade production-path backtests: every trade opened and closed before the holdout start.
5. No holdout evaluation artefact exists (V2 holdout never opened; V3 results mark it sealed).
6. Forward experiments started after the prospective boundary (2026-12-04T00:00Z).
"""

from __future__ import annotations

import hashlib
import json
import sys
import zipfile
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
HOLD = pd.Timestamp("2025-06-01T00:00:00Z")
PROSPECTIVE = pd.Timestamp("2026-12-04T00:00:00Z")
DATA = ROOT / "user_data" / "data" / "binance"


def dev_hash(f: Path) -> dict[str, Any]:
    df = pd.read_feather(f)
    d = df[df["date"] < HOLD][["date", "open", "high", "low", "close", "volume"]].reset_index(drop=True)
    h = pd.util.hash_pandas_object(d, index=True).to_numpy().tobytes()
    return {"rows": int(len(d)), "sha256": hashlib.sha256(h).hexdigest()}


def main() -> int:
    out: dict[str, Any] = {"holdout_start": str(HOLD), "checks": {}}
    rec = json.loads((ROOT / "reports" / "research_v2" / "dev_data_hashes.json").read_text())["files"]
    same = {}
    for name, v in rec.items():
        now = dev_hash(DATA / name)
        same[name] = now["sha256"] == v["sha256"] and now["rows"] == v["rows"]
    out["checks"]["dev_data_unchanged_since_v2"] = {"ok": all(same.values()), "files": same}

    from trademind.research import engine as E

    ends = {}
    for tf in ("1h", "4h"):
        m = E.build_market(tf, ["BTC/USDT", "ETH/USDT"], DATA, end="2025-06-01")
        ends[tf] = str(max(fr["date"].max() for fr in m.frames.values()))
    out["checks"]["research_markets_truncated"] = {"ok": all(pd.Timestamp(v) < HOLD for v in ends.values()), "last_candle": ends}

    worst: dict[str, Any] = {"files": 0, "max_entry": None, "max_exit": None}
    for d in (ROOT / "user_data" / "research_cache" / "v2" / "trades", ROOT / "user_data" / "research_cache" / "v3" / "trades",
              ROOT / "user_data" / "research_cache" / "v2" / "configs"):
        for p in d.glob("*.parquet"):
            t = pd.read_parquet(p, columns=["entry_time", "exit_time"])
            if not len(t):
                continue
            worst["files"] += 1
            for k, c in (("max_entry", "entry_time"), ("max_exit", "exit_time")):
                v = t[c].max()
                worst[k] = v if worst[k] is None or v > worst[k] else worst[k]
    out["checks"]["research_trades_before_holdout"] = {"ok": worst["max_exit"] is not None and worst["max_exit"] <= HOLD,
                                                       "files": worst["files"], "max_entry": str(worst["max_entry"]),
                                                       "max_exit": str(worst["max_exit"])}

    ft = {}
    for z in (ROOT / "reports" / "runs" / "v3_ft").glob("*/results/backtest-result-*.zip"):
        with zipfile.ZipFile(z) as zf:
            js = [n for n in zf.namelist() if n.endswith(".json") and "_config" not in n and "meta" not in n]
            data = json.loads(zf.read(js[0]))
        trades = next(iter(data["strategy"].values()))["trades"]
        mx = max((pd.Timestamp(t["close_date"]) for t in trades), default=None)
        ft[z.parent.parent.name] = {"trades": len(trades), "max_close": str(mx), "ok": mx is None or mx <= HOLD}
    out["checks"]["freqtrade_v3_backtests_before_holdout"] = {"ok": all(v["ok"] for v in ft.values()) if ft else None, "runs": ft}

    v2g = json.loads((ROOT / "reports" / "research_v2" / "gates.json").read_text())
    v3r = ROOT / "reports" / "research_v3" / "results.json"
    hold_files = [str(p.relative_to(ROOT)) for p in (ROOT / "reports").rglob("*holdout*") if p.is_file()
                  and "audit" not in p.name]
    out["checks"]["holdout_not_opened"] = {
        "ok": v2g.get("holdout", "").startswith("SEALED") and not hold_files and
        (not v3r.exists() or json.loads(v3r.read_text()).get("holdout", "").startswith("SEALED")),
        "v2_gate_holdout": v2g.get("holdout"), "holdout_result_files": hold_files}

    led = json.loads((ROOT / "reports" / "research_v3" / "forward_ledger.json").read_text())["experiments"]
    starts = {k: v["started_at"] for k, v in led.items()}
    out["checks"]["forward_experiments_prospective"] = {"ok": all(pd.Timestamp(v) >= PROSPECTIVE for v in starts.values()),
                                                         "starts": starts}
    out["disclosures"] = [
        "The development data files on disk also contain holdout-period candles (downloaded in V1/V2). Research code "
        "truncates at 2025-06-01 before computing anything; check 2 verifies this for V3.",
        "The live experiment bots warm up their indicators on recent candles (startup history reaching back into the "
        "holdout window). That is not a holdout evaluation: no strategy is selected or scored on those candles, and forward "
        "evidence counts only trades opened after each experiment's start time.",
        "During V3, the agent saw a BTC price of about 51.7k on 2026-12-04 (vs about 105k at the holdout start), as "
        "disclosed in config/research_v3.json. No holdout performance figure was computed or viewed.",
    ]
    out["all_ok"] = all(c["ok"] is not False for c in out["checks"].values())
    p = ROOT / "reports" / "research_v3" / "holdout_audit.json"
    p.write_text(json.dumps(out, indent=2, default=str) + "\n")
    for k, c in out["checks"].items():
        print(f"  [{'OK ' if c['ok'] else 'N/A' if c['ok'] is None else 'FAIL'}] {k}")
    print(f"wrote {p.relative_to(ROOT)}  all_ok={out['all_ok']}")
    return 0 if out["all_ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
