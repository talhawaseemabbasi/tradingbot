"""One-screen daily operational check (run inside a container via `make daily`; read-only).

Answers: are all workers alive (heartbeats), are the experiments healthy and frozen, is market data fresh, are backups
current AND verified, are the databases intact, were there unexpected errors in the last 24 h, has any risk limit or
kill switch fired, and is the system still locked against live trading. Exit code 1 if anything needs attention.
(`make daily` adds the host view: container health and CPU/memory use.)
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


# By-design messages logged at CRITICAL on every start (counted and shown, but not treated as unexpected errors).
EXPECTED_LOG_LINES = (
    "process_block: config:shadow_only",   # the AI shadow bot is deliberately barred from trading
    "raised exception CandidateRejected",  # champion/challenger gate rejected a retrained shadow model (by design)
)
EXPECTED_SEEN: dict[str, int] = {}


def log_errors(since: datetime) -> dict[str, tuple[int, str]]:
    """Unexpected ERROR/CRITICAL lines in Freqtrade logs since `since` (log timestamps are UTC)."""
    out: dict[str, tuple[int, str]] = {}
    for log in sorted((ROOT / "user_data/logs").rglob("freqtrade.log")):
        n, last = 0, ""
        try:
            lines = log.read_text(errors="ignore").splitlines()[-20000:]
        except OSError:
            continue
        for raw in lines:
            if " - ERROR - " not in raw and " - CRITICAL - " not in raw:
                continue
            try:
                ts = datetime.strptime(raw[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
            except ValueError:
                continue
            if ts < since:
                continue
            if any(e in raw for e in EXPECTED_LOG_LINES):
                key = str(log.parent.relative_to(ROOT / "user_data/logs"))
                EXPECTED_SEEN[key] = EXPECTED_SEEN.get(key, 0) + 1
                continue
            n, last = n + 1, raw
        if n:
            out[str(log.parent.relative_to(ROOT / "user_data/logs"))] = (n, last)
    return out


def live_lock() -> dict[str, object]:
    """Evidence that real-money trading cannot run: dry-run configs, no live config/activation, gate NOT ELIGIBLE."""
    evidence: list[str] = []
    problems: list[str] = []
    paper = json.loads((ROOT / "config.paper.json").read_text())
    (evidence if paper.get("dry_run") is True else problems).append("config.paper.json dry_run=true")
    exp_ok = all(json.loads(o.read_text()).get("dry_run") is True for o in (ROOT / "config/experiments").glob("EXP_*/override.json"))
    (evidence if exp_ok else problems).append("all experiment accounts dry_run=true")
    (problems if (ROOT / "config.live.json").exists() else evidence).append("no config.live.json")
    (problems if (ROOT / "user_data/state/live/ACTIVATION.json").exists() else evidence).append("no live activation record")
    try:
        vg = json.loads((ROOT / "reports/VALIDATION_GATE.json").read_text())
        (evidence if vg.get("live_eligibility") == "NOT ELIGIBLE" else problems).append(f"gate {vg.get('live_eligibility')}")
    except Exception:
        evidence.append("no validation gate file (live preflight refuses)")
    return {"locked": not problems, "evidence": evidence, "problems": problems}


def main() -> int:
    print(f"TradeMind daily check  {NOW.isoformat(timespec='seconds')}  (paper / experimental paper only; live is locked)")
    print("Bots")
    for label, rel in [("paper bot (tradebot)", "paper"), ("AI shadow", "ai_shadow")] + \
            [(f"experiment {d.name}", f"experiments/{d.name}") for d in sorted((ROOT / "user_data/state/experiments").glob("EXP_*"))]:
        age, halts, kill = heartbeat(ROOT / "user_data/state" / rel)
        ok = age is not None and age < 600 and not halts and not kill
        line(ok, label, f"heartbeat {f'{age:.0f}s ago' if age is not None else 'missing'}"
                        f"{'; HALTS ' + ','.join(halts) if halts else ''}{'; KILL SWITCH ENGAGED' if kill else ''}")
    print("Scheduler")
    try:
        st = json.loads((ROOT / "user_data/state/scheduler.json").read_text())
        age = (NOW - parse_iso(st["heartbeat"])).total_seconds()
        line(age < 300, "scheduler heartbeat", f"{age:.0f}s ago")
        started = parse_iso(st["started_at"]) if st.get("started_at") else None
        for job, period in [("data_sync", 2), ("experiments_report", 2), ("daily_summary", 26), ("backup", 26),
                            ("integrity", 26), ("backup_verify", 26)]:
            last = st.get("last_runs", {}).get(job)
            res = (st.get("results") or {}).get(job)
            err = isinstance(res, dict) and "error" in res
            pending = last is None and started is not None and NOW - started < timedelta(hours=period)
            ok = (pending or (last is not None and NOW - parse_iso(last) < timedelta(hours=period))) and not err
            line(ok, f"job {job}", (f"last {last}" if last else ("first run pending (scheduler started "
                 f"{started.isoformat(timespec='minutes')})" if pending else "never"))
                 + (f" ERROR {res['error'][:80]}" if err else ""))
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
    print("Experiments (SIMULATED experimental paper; never production validation)")
    try:
        from trademind import experiments as X

        for e in X.summary(ROOT, NOW)["experiments"]:
            ok = e["status"] == "running" and e["config_intact"] and not e["code_changed_since_start"] and not e["errors"]
            line(ok, e["experiment_id"], f"{e['status']}, day {e['days_elapsed']:.1f}, {e['closed_trades']} closed / "
                 f"{len(e['open_positions'])} open, equity {e['equity']:.2f} USDT (reserve {e['reserved_usdt']:.2f}), "
                 f"{e['validation_status']}" + ("" if e["config_intact"] else "; CONFIG CHANGED")
                 + ("; code changed (no event logged)" if e["code_changed_since_start"] else "")
                 + (f"; {'; '.join(e['errors'])[:80]}" if e["errors"] else ""))
    except Exception as exc:
        line(False, "experiments", f"status unavailable: {type(exc).__name__}: {exc}")
    print("Risk limits")
    halted = []
    rels = ["paper", "ai_shadow"] + [f"experiments/{d.name}" for d in sorted((ROOT / "user_data/state/experiments").glob("EXP_*"))]
    for rel in rels:
        _, halts, kill = heartbeat(ROOT / "user_data/state" / rel)
        if halts or kill:
            halted.append(f"{rel}: {','.join(halts)}{' KILL' if kill else ''}")
    line(not halted, "risk limits / kill switches", "none reached" if not halted else "; ".join(halted))
    print("Integrity and backups")
    from trademind import ops

    integ = ops.integrity(ROOT)
    line(integ["ok"], "database integrity", f"{integ['checked']} SQLite DBs quick_check ok" if integ["ok"]
         else f"PROBLEMS {integ['problems']}")
    bk = ops.verify_latest_backups(ROOT, now=NOW)
    for label, r in bk["accounts"].items():
        detail = "verified" if r["ok"] else ("; ".join(r.get("problems", [])) or r.get("problem", ""))
        line(r["ok"], f"backup {label}", f"{r.get('snapshot') or 'none'} {detail}")
    try:
        rt = json.loads((ROOT / "reports/ops/restore_test.json").read_text())
        line(rt["ok"] and NOW - parse_iso(rt["at"]) < timedelta(days=8), "restore test", f"{'PASS' if rt['ok'] else 'FAIL'} at {rt['at']}")
    except Exception:
        line(False, "restore test", "never run (weekly, Sundays)")
    print("Unexpected errors (last 24 h)")
    errs = log_errors(NOW - timedelta(hours=24))
    if not errs:
        line(True, "bot logs", "no ERROR/CRITICAL lines")
    for name, (n, last) in errs.items():
        line(False, f"log {name}", f"{n} ERROR/CRITICAL line(s); last: {last[:110]}")
    for name, n in EXPECTED_SEEN.items():
        print(f"  [info] log {name:24} {n} expected by-design line(s) (shadow_only block / rejected retrain candidates) not counted")
    print("Live trading lock")
    lock = live_lock()
    line(bool(lock["locked"]), "live trading", ("LOCKED (" + "; ".join(lock["evidence"]) + ")") if lock["locked"]
         else "NOT LOCKED: " + "; ".join(lock["problems"]))
    out = ROOT / "reports/ops/OUTAGES.md"
    if out.exists():
        rows = [r for r in out.read_text().splitlines() if r.startswith("| 20")]
        print(f"Recorded outages: {len(rows)}" + (f" (latest: {rows[-1][:90]})" if rows else ""))
    print("RESULT:", "all checks OK" if not problems else f"{len(problems)} item(s) need attention: {', '.join(problems)}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
