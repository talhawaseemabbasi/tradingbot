"""V3 forward experiment accounts - status / ledger / report (read-only on the trade databases).

Run inside a container (SQLite WAL is not safe across the host/VM boundary), e.g. `make experiments`:
  docker compose exec -T tradebot-scheduler python scripts/experiments.py status
Commands:
  status                      table of every experiment account
  report                      write reports/research_v3/forward_status.json (+ one line per day in forward_daily.jsonl)
  start EXP_ID --at ISO       record the start in the append-only ledger (once; never moved)
  event EXP_ID KIND MESSAGE   record an operational event (code_update, outage, restart, version_change)
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from trademind import experiments as X  # noqa: E402


def _fmt(v: object, pct: bool = False) -> str:
    if v is None:
        return "n/a"
    if isinstance(v, float):
        return f"{v * 100:.2f}%" if pct else f"{v:.3f}"
    return str(v)


def status() -> dict:
    s = X.summary(ROOT)
    print(f"V3 forward experiments - evidence: {s['evidence']} (NOT production validation)  {s['generated_at']}")
    print(f"{'experiment':16} {'status':9} {'days':>6} {'left':>6} {'closed':>6} {'open':>4} {'win%':>7} {'PF':>6} "
          f"{'net USDT':>9} {'equity':>8} {'maxDD':>7} {'down h':>6}  verdict")
    for e in s["experiments"]:
        print(f"{e['experiment_id']:16} {e['status']:9} {_fmt(e['days_elapsed']):>6} {_fmt(e['days_remaining_to_minimum']):>6} "
              f"{e['closed_trades']:>6} {len(e['open_positions']):>4} {_fmt(e['win_rate'], True):>7} {_fmt(e['profit_factor']):>6} "
              f"{_fmt(e['realized_usdt']):>9} {_fmt(e['equity']):>8} {_fmt(e['max_drawdown_sampled'], True):>7} "
              f"{_fmt(e['downtime_hours']):>6}  {e['verdict']}")
        for err in e["errors"]:
            print(f"{'':16} ! {err}")
        if e.get("code_changed_since_start"):
            print(f"{'':16} ! strategy/risk code changed since start without a recorded code_update event")
    return s


def report() -> None:
    X.write_report(ROOT)
    print("wrote reports/research_v3/forward_status.json")


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sub.add_parser("report")
    st = sub.add_parser("start")
    st.add_argument("exp_id")
    st.add_argument("--at", default=None)
    st.add_argument("--container", default="")
    st.add_argument("--note", default="")
    ev = sub.add_parser("event")
    ev.add_argument("exp_id")
    ev.add_argument("kind", choices=["code_update", "outage", "restart", "version_change", "note"])
    ev.add_argument("message")
    a = ap.parse_args()
    if a.cmd == "status":
        status()
    elif a.cmd == "report":
        report()
    elif a.cmd == "start":
        at = datetime.fromisoformat(a.at) if a.at else datetime.now(UTC)
        ok = X.record_start(ROOT, a.exp_id, at, a.container, a.note)
        print("recorded" if ok else "already recorded (start times are never moved)")
    elif a.cmd == "event":
        X.record_event(ROOT, a.exp_id, datetime.now(UTC), a.kind, a.message)
        print("recorded")
    return 0


if __name__ == "__main__":
    sys.exit(main())
