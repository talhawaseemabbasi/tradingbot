"""One-screen daily operational check (run inside a container via `make daily`; read-only).

Checks: paper bot / AI shadow / experiment heartbeats, scheduler heartbeat and job results, market-data freshness,
latest backups, kill switch / halts and the recorded outage log. Exit code 1 if anything needs attention.
"""

from __future__ import annotations

import json
import shutil
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from trademind.risk.state import RiskStateStore, parse_iso  # noqa: E402

NOW = datetime.now(UTC)
problems: list[str] = []


def line(ok: bool, label: str, detail: str) -> None:
    print(f"  [{'OK ' if ok else 'ATTN'}] {label:28} {detail}")
    if not ok:
        problems.append(label)


def heartbeat(state: Path) -> tuple[float | None, list[str], bool]:
    db = state / "risk_state.sqlite"
    if not db.exists():
        return None, [], False
    s = RiskStateStore(db, read_only=True)
    try:
        hb = s.get("heartbeat") or {}
        halts = sorted(s.get("halts", {}) or {})
    finally:
        s.close()
    age = (NOW - parse_iso(hb["ts"])).total_seconds() if hb.get("ts") else None
    return age, halts, (state / "KILL_SWITCH.json").exists()


def main() -> int:
    print(f"TradeMind daily check  {NOW.isoformat(timespec='seconds')}  (paper / experimental paper only; live is locked)")
    print("Bots")
    for label, rel in [("paper bot (tradebot)", "paper"), ("AI shadow", "ai_shadow")] + \
            [(f"experiment {d.name}", f"experiments/{d.name}") for d in sorted((ROOT / "user_data/state/experiments").glob("EXP_*"))]:
        age, halts, kill = heartbeat(ROOT / "user_data/state" / rel)
        ok = age is not None and age < 600 and not halts and not kill
        line(ok, label, f"heartbeat {('%.0fs ago' % age) if age is not None else 'missing'}"
                        f"{'; HALTS ' + ','.join(halts) if halts else ''}{'; KILL SWITCH ENGAGED' if kill else ''}")
    print("Scheduler")
    try:
        st = json.loads((ROOT / "user_data/state/scheduler.json").read_text())
        age = (NOW - parse_iso(st["heartbeat"])).total_seconds()
        line(age < 300, "scheduler heartbeat", f"{age:.0f}s ago")
        for job, period in [("data_sync", 2), ("experiments_report", 2), ("daily_summary", 26), ("backup", 26)]:
            last = st.get("last_runs", {}).get(job)
            res = (st.get("results") or {}).get(job)
            ok = last is not None and NOW - parse_iso(last) < timedelta(hours=period) and not (isinstance(res, dict) and "error" in res)
            line(ok, f"job {job}", f"last {last or 'never'}" + (f" ERROR {res['error'][:80]}" if isinstance(res, dict) and "error" in res else ""))
    except Exception as exc:
        line(False, "scheduler state", f"unreadable: {type(exc).__name__}")
    print("Data")
    try:
        import pandas as pd

        for pair in ("BTC_USDT", "ETH_USDT"):
            df = pd.read_feather(ROOT / f"user_data/data/binance/{pair}-15m.feather", columns=["date"])
            last = pd.Timestamp(df["date"].max()).to_pydatetime()
            lag = (NOW - last).total_seconds() / 3600
            line(lag < 3, f"{pair} 15m candles", f"latest {last.isoformat(timespec='minutes')} ({lag:.1f} h old)")
    except Exception as exc:
        line(False, "market data", f"unreadable: {type(exc).__name__}")
    du = shutil.disk_usage(ROOT)
    line(du.free / du.total > 0.1, "disk free", f"{du.free / 1e9:.1f} GB ({du.free / du.total:.0%})")
    print("Backups")
    for mode in ("paper", "ai_shadow", "experiments"):
        base = ROOT / "user_data/backups" / mode
        snaps = sorted(p for p in base.rglob("MANIFEST.json")) if base.exists() else []
        latest = max((p.parent.name for p in snaps), default=None)
        line(latest is not None, f"backup {mode}", f"latest {latest or 'none yet (daily 00:20 UTC)'}")
    out = ROOT / "reports/ops/OUTAGES.md"
    if out.exists():
        rows = [r for r in out.read_text().splitlines() if r.startswith("| 20")]
        print(f"Recorded outages: {len(rows)}" + (f" (latest: {rows[-1][:90]})" if rows else ""))
    print("RESULT:", "all checks OK" if not problems else f"{len(problems)} item(s) need attention: {', '.join(problems)}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
