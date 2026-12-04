#!/usr/bin/env python3
"""TradeMind operator CLI (local only). Paper is the default mode everywhere.

  status        risk/kill-switch/heartbeat/model status (read-only)
  kill          engage the persistent kill switch (blocks entries; exits/stops keep running)
  unkill        disengage the kill switch (interactive confirmation + reason)
  risk-reset    clear a halt after human review (interactive)
  resolve-intent  mark an unresolved entry intent as resolved after checking the exchange manually
  paper-report  compute paper-trading evidence (days, continuity, incidents) from the paper state DB
  live-preflight  run all live-activation checks and print failures (no secrets printed)
  live-activate   preflight + interactive confirmation -> short-lived single-use activation record
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(os.environ.get("TRADEMIND_ROOT", Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(ROOT / "backend"))

from trademind.risk import killswitch  # noqa: E402  (stdlib-only import)
from trademind.risk.state import RiskStateStore, parse_iso  # noqa: E402  (stdlib-only import)


def mode_config(mode: str) -> dict:
    path = ROOT / ("config.paper.json" if mode == "paper" else "config.live.json")
    if not path.exists():
        if mode == "live":
            raise SystemExit("config.live.json not found - live mode is not configured (this is the safe default)")
        raise SystemExit(f"{path} missing")
    return json.loads(path.read_text())


def state_dir(mode: str) -> Path:
    try:
        cfg = mode_config(mode)
        return ROOT / cfg.get("trademind", {}).get("state_dir", f"user_data/state/{mode}")
    except SystemExit:
        return ROOT / f"user_data/state/{mode}"


def require_tty(what: str) -> None:
    if not sys.stdin.isatty():
        raise SystemExit(f"Refusing: {what} requires an interactive terminal (human review).")
    if os.environ.get("CI"):
        raise SystemExit(f"Refusing: {what} is disabled in CI.")


def typed_confirm(phrase: str) -> bool:
    print(f"Type exactly '{phrase}' to continue:")
    return sys.stdin.readline().strip() == phrase


def open_store(mode: str, read_only: bool = True) -> RiskStateStore | None:
    db = state_dir(mode) / "risk_state.sqlite"
    if not db.exists():
        return None
    return RiskStateStore(db, read_only=read_only)


def cmd_status(a: argparse.Namespace) -> int:
    sd = state_dir(a.mode)
    now = datetime.now(UTC)
    print(f"mode: {a.mode.upper()}   state dir: {sd.relative_to(ROOT)}")
    ks = killswitch.read(sd)
    print(f"kill switch: {'ENGAGED - ' + str(ks.get('reason')) if ks else 'disengaged'}")
    s = open_store(a.mode)
    if s is None:
        print("risk state DB not found (bot has not run in this mode yet)")
        return 0
    try:
        kv = s.all_kv()
        hb = kv.get("heartbeat")
        if hb:
            age = (now - parse_iso(hb["ts"])).total_seconds()
            print(f"heartbeat: {hb['ts']} ({age:.0f}s ago){'  <-- STALE' if age > 300 else ''}  "
                  f"open trades: {hb.get('open_trades')}  equity: {hb.get('equity')}")
            if hb.get("process_blocks"):
                print(f"process blocks: {hb['process_blocks']}")
        else:
            print("heartbeat: none")
        halts = kv.get("halts") or {}
        print(f"halts: {json.dumps(halts, indent=2) if halts else 'none'}")
        cd = kv.get("cooldown_until")
        print(f"cooldown until: {cd if cd and parse_iso(cd) > now else 'none'}")
        print(f"reconciled at: {kv.get('reconciled_at')}  HWM: {kv.get('hwm')}  "
              f"day: {kv.get('day')} start equity: {kv.get('day_start_equity')}")
        intents = s.query("SELECT intent_id, pair, status, created_at, note FROM intents "
                          "WHERE status IN ('approved','submitted','unresolved') ORDER BY created_at")
        print(f"open intents: {intents or 'none'}")
        print("\nlast decisions:")
        for r in s.query("SELECT ts, pair, stage, approved, reasons FROM decisions ORDER BY id DESC LIMIT ?", (a.n,)):
            print(f"  {r['ts'][:19]} {r['pair']:<9} {r['stage']:<8} {'APPROVED' if r['approved'] else 'rejected'} {r['reasons']}")
        print("\nlast events:")
        for r in s.query("SELECT ts, severity, kind, message FROM events ORDER BY id DESC LIMIT ?", (a.n,)):
            print(f"  {r['ts'][:19]} {r['severity']:<8} {r['kind']}: {r['message']}")
    finally:
        s.close()
    return 0


def cmd_kill(a: argparse.Namespace) -> int:
    sd = state_dir(a.mode)
    payload = killswitch.engage(sd, a.reason, operator=os.environ.get("USER", "operator"))
    s = open_store(a.mode, read_only=False)
    if s is not None:
        s.log_event(datetime.now(UTC), "critical", "kill_switch_engaged", a.reason)
        s.close()
    print(f"KILL SWITCH ENGAGED for {a.mode.upper()}: {payload}")
    print("New entries are blocked and pending entry orders will be cancelled on the next check.")
    print("Open positions are NOT liquidated; their stops/exits remain managed. To exit positions manually, use")
    print("the exchange UI (live) or `make stop` after reviewing docs/RUNBOOK.md.")
    return 0


def cmd_unkill(a: argparse.Namespace) -> int:
    sd = state_dir(a.mode)
    if not killswitch.is_engaged(sd):
        print("kill switch is not engaged")
        return 0
    require_tty("disengaging the kill switch")
    print(f"Current: {killswitch.read(sd)}")
    reason = input("Reason for disengaging (what was reviewed?): ").strip()
    if len(reason) < 10 or not typed_confirm(f"DISENGAGE {a.mode.upper()}"):
        print("aborted")
        return 1
    killswitch.disengage(sd)
    s = open_store(a.mode, read_only=False)
    if s is not None:
        s.log_event(datetime.now(UTC), "warning", "kill_switch_disengaged", reason)
        s.close()
    print("kill switch disengaged")
    return 0


def _engine(mode: str):  # type: ignore[no-untyped-def]
    from trademind.risk.config import load_risk_config
    from trademind.risk.engine import RiskEngine

    cfg = mode_config(mode)
    tm = cfg.get("trademind", {})
    risk = load_risk_config(ROOT / tm.get("risk_config", "config/risk.example.json"))
    store = RiskStateStore(state_dir(mode) / "risk_state.sqlite")
    return RiskEngine(risk, store, state_dir(mode), "live" if mode == "live" else "dry_run", "operator-cli")


def cmd_risk_reset(a: argparse.Namespace) -> int:
    require_tty("clearing a risk halt")
    eng = _engine(a.mode)
    halts = eng.halts()
    if a.kind not in halts:
        print(f"no active halt '{a.kind}'. Active: {list(halts)}")
        return 1
    print(json.dumps(halts[a.kind], indent=2))
    note = input("Describe the review performed (min 20 chars): ").strip()
    if len(note) < 20 or not typed_confirm(f"CLEAR {a.kind.upper()}"):
        print("aborted")
        return 1
    eng.clear_halt(datetime.now(UTC), a.kind, f"{os.environ.get('USER', 'operator')}: {note}")
    print(f"halt '{a.kind}' cleared. Entries resume only if every other check passes.")
    return 0


def cmd_resolve_intent(a: argparse.Namespace) -> int:
    require_tty("resolving an order intent")
    eng = _engine(a.mode)
    intent = eng.store.get_intent(a.intent_id)
    if not intent:
        print("intent not found")
        return 1
    print(json.dumps(intent, indent=2))
    note = input("What did you verify on the exchange (orders, fills, balances)? ").strip()
    if len(note) < 20 or not typed_confirm("RESOLVED"):
        print("aborted")
        return 1
    eng.resolve_intent_manually(datetime.now(UTC), a.intent_id, note)
    print("intent marked resolved; restart the bot so it reconciles again before any entry")
    return 0


def _journal(mode: str) -> Any:
    from trademind.ft.order_journal import OrderJournal

    path = state_dir(mode) / "order_journal.sqlite"
    return OrderJournal(path) if path.exists() else None


def cmd_orders(a: argparse.Namespace) -> int:
    """List order-journal rows that are not final (live only; dry-run never journals)."""
    from trademind.ft import order_journal as OJ

    j = _journal(a.mode)
    if j is None:
        print(f"no order journal for {a.mode} (it exists only after a live start)")
        return 0
    rows = j.rows(None if a.all else OJ.BLOCKING | {OJ.SENDING})
    for r in rows:
        print(f"{r['created_at'][:19]}  {r['state']:16} {r['purpose']:8} {r['side']:4} {r['symbol']:10} "
              f"coid={r['coid']} exchange_id={r['exchange_order_id']} filled={r['filled']} note={r['note'] or ''}")
    print(f"{len(rows)} row(s); blocking reasons now: {j.blocking_reasons(datetime.now(UTC))}")
    return 0


def cmd_resolve_order(a: argparse.Namespace) -> int:
    """Operator resolution of an uncertain order after checking the exchange (safe manual fallback)."""
    require_tty("resolving an uncertain exchange order")
    j = _journal(a.mode)
    row = j.get(a.coid) if j is not None else None
    if not row:
        print("order not found in the journal")
        return 1
    print(json.dumps(row, indent=2))
    note = input("What did you verify on the exchange (order history by client id, fills, balances, action taken)? ").strip()
    if len(note) < 20 or not typed_confirm("RESOLVED"):
        print("aborted")
        return 1
    j.resolve_operator(a.coid, note, datetime.now(UTC))
    print("order marked resolved by operator. New entries stay blocked while any other uncertain order exists.")
    return 0


def cmd_paper_report(a: argparse.Namespace) -> int:
    s = open_store("paper")
    if s is None:
        print("no paper state yet")
        return 1
    try:
        eq = s.query("SELECT ts, equity, drawdown FROM equity ORDER BY ts")
        events = s.query("SELECT ts, severity, kind, message FROM events WHERE severity='critical' ORDER BY id")
        halts = s.get("halts", {}) or {}
    finally:
        s.close()
    if not eq:
        print("no equity samples yet")
        return 1
    ts = [parse_iso(r["ts"]) for r in eq]
    gaps = [(ts[i - 1], ts[i]) for i in range(1, len(ts)) if ts[i] - ts[i - 1] > timedelta(hours=1)]
    longest_run = timedelta(0)
    run_start = ts[0]
    for prev, nxt in gaps:
        longest_run = max(longest_run, prev - run_start)
        run_start = nxt
    longest_run = max(longest_run, ts[-1] - run_start)
    evidence = {
        "generated_at": datetime.now(UTC).isoformat(),
        "first_sample": ts[0].isoformat(), "last_sample": ts[-1].isoformat(),
        "span_days": round((ts[-1] - ts[0]).total_seconds() / 86400, 2),
        "continuous_days": round(longest_run.total_seconds() / 86400, 2),
        "outages_over_1h": [{"from": a_.isoformat(), "to": b.isoformat()} for a_, b in gaps],
        "equity_first": eq[0]["equity"], "equity_last": eq[-1]["equity"],
        "max_drawdown_sampled": max(r["drawdown"] for r in eq),
        "critical_events": events[-50:],
        "unresolved_incidents": bool(halts),
        "note": "Paper results come from simulated fills and do not establish live profitability.",
    }
    out = ROOT / "reports" / "paper_evidence.json"
    out.write_text(json.dumps(evidence, indent=2))
    print(json.dumps({k: v for k, v in evidence.items() if k != "critical_events"}, indent=2))
    print(f"wrote {out.relative_to(ROOT)}")
    return 0


def _load_env_file(path: Path) -> dict[str, str]:
    env = {}
    if path.exists():
        for line in path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def cmd_live_preflight(a: argparse.Namespace, quiet: bool = False):  # type: ignore[no-untyped-def]
    from trademind.live_guard import preflight

    env = {**_load_env_file(ROOT / ".env.live"), **os.environ}
    res = preflight(ROOT / "config.live.json", ROOT, env)
    if not quiet:
        print("LIVE PREFLIGHT:", "PASS" if res.ok else "FAIL")
        for f in res.failures:
            print("  -", f)
    return res


def cmd_live_activate(a: argparse.Namespace) -> int:
    from trademind.live_guard import interactive_confirm, write_activation

    res = cmd_live_preflight(a)
    if not res.ok:
        print("Live activation refused. The system remains paper-only.")
        return 2
    cfg = mode_config("live")
    capital = float(res.evidence.get("live_max_capital") or 0)
    if not interactive_confirm(capital, cfg.get("stake_currency", "USDT")):
        print("Confirmation not given. Live activation refused.")
        return 2
    path = write_activation(state_dir("live"), res.evidence, os.environ.get("USER", "operator"))
    print(f"activation written: {path.relative_to(ROOT)} (single use, expires in 15 minutes)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mode", choices=["paper", "live"], default="paper")
    sub = ap.add_subparsers(dest="cmd", required=True)
    st = sub.add_parser("status")
    st.add_argument("-n", type=int, default=10)
    k = sub.add_parser("kill")
    k.add_argument("--reason", default="manual kill switch")
    sub.add_parser("unkill")
    rr = sub.add_parser("risk-reset")
    rr.add_argument("kind")
    ri = sub.add_parser("resolve-intent")
    ri.add_argument("intent_id")
    od = sub.add_parser("orders")
    od.add_argument("--all", action="store_true")
    ro = sub.add_parser("resolve-order")
    ro.add_argument("coid")
    sub.add_parser("paper-report")
    sub.add_parser("live-preflight")
    sub.add_parser("live-activate")
    a = ap.parse_args()
    if a.cmd == "live-preflight":
        return 0 if cmd_live_preflight(a).ok else 2
    return {
        "status": cmd_status, "kill": cmd_kill, "unkill": cmd_unkill, "risk-reset": cmd_risk_reset,
        "resolve-intent": cmd_resolve_intent, "paper-report": cmd_paper_report, "live-activate": cmd_live_activate,
        "orders": cmd_orders, "resolve-order": cmd_resolve_order,
    }[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
