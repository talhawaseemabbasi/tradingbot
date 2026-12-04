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


def markdown() -> None:
    s = X.summary(ROOT)
    led = X.read_ledger(ROOT)["experiments"]
    pct = lambda v: "n/a" if v is None else f"{v * 100:.2f}%"  # noqa: E731
    num = lambda v, nd=2: "n/a" if v is None else f"{v:.{nd}f}"  # noqa: E731
    L = ["# V3 forward (prospective) experiments", "",
         f"Status generated {s['generated_at']} by `scripts/experiments.py markdown` (regenerate any time; daily snapshots in "
         "`reports/research_v3/forward_daily.jsonl`).", "",
         "**Evidence label: experimental paper.** These are research accounts with simulated fills on live market data, "
         "100 USDT virtual each. They do **not** count as approved production validation, they never promote a strategy "
         "automatically, and early results are statistically meaningless. 30+ closed trades and the 90-day minimum are both "
         "required before any evaluation.", "",
         "## Design", "",
         "* Four separate Freqtrade dry-run bots (`tradebot-exp-*` containers). Each has its own trade DB, risk state, risk "
         "configuration and frozen registry under `config/experiments/<ID>/` and `user_data/state/experiments/<ID>/`. Execution "
         "goes through the real Freqtrade + TradeMind risk-engine path (15m candles, order book prices, simulated fills, 0.1% fee).",
         "* Each strategy entry carries a SHA-256 `frozen_hash`, and the bot refuses an edited entry. Any change becomes a new "
         "version with a new start time; start times are never moved (`reports/research_v3/forward_ledger.json`).",
         "* Risk limits are the production paper limits (0.5% risk per trade, 1% open risk, 2 positions, 2% daily loss, "
         "3-loss cooldown, 10% drawdown halt). The only difference is that max stop = 5% (1h) / 8% (4h), the stop distances the "
         "strategies were researched with. Position size shrinks accordingly, so the money at risk per trade is unchanged. A "
         "drawdown halt stops that account until a human reviews it, and the halt is recorded as an outcome.",
         "* Experiment accounts cannot run live: a live process refuses them (tested). The main paper bot ignores experiment entries.",
         "* Downtime is measured from gaps of more than 15 minutes in the 5-minute equity samples and reported per account. "
         "Host or Docker outages are also logged in `reports/ops/OUTAGES.md`.",
         "* Dashboard: Experiments page (`/api/v3/experiments`, `/api/v3/comparison`).", "",
         "| experiment | strategy (frozen) | why it is tested | started (UTC) | config hash |", "|---|---|---|---|---|"]
    why = {"EXP_BO1H_v1": "V2 C_breakout@1h: strongest raw significance (p 0.0008); failed Holm, DSR, max drawdown and regime stability",
           "EXP_BO4H_v1": "V2 C_breakout@4h: INCONCLUSIVE: too few trades (149 < 200), failed Holm and DSR; passed PF, drawdown, cost, random-entry, block, regime and pair gates",
           "EXP_MOM4H_v1": "V2 D_momentum@4h: positive, but failed Holm and DSR",
           "EXP_ADAPT4H_v1": "V2 ADAPTIVE@4h: regime-gated union of last-block configs; failed Holm and DSR"}
    for e in s["experiments"]:
        strat = "; ".join(f"{x['family']} {x['tf']} {x['params']}" + (f" regimes {x['allowed_regimes']}" if x["allowed_regimes"] else "")
                          for x in e["strategies"])
        L.append(f"| {e['experiment_id']} | {strat} | {why.get(e['experiment_id'], '')} | {e['started_at']} | `{(e['config_hash'] or '')[:12]}` |")
    L += ["", "## Current status", "",
          "| experiment | status | days | days to 90 | closed trades | open | win rate | PF | realized USDT | equity | max DD | downtime h | verdict |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for e in s["experiments"]:
        L.append(f"| {e['experiment_id']} | {e['status']} | {num(e['days_elapsed'])} | {num(e['days_remaining_to_minimum'])} | "
                 f"{e['closed_trades']} | {len(e['open_positions'])} | {pct(e['win_rate'])} | {num(e['profit_factor'])} | "
                 f"{num(e['realized_usdt'], 3)} | {num(e['equity'])} | {pct(e['max_drawdown_sampled'])} | {num(e['downtime_hours'])} | "
                 f"{e['verdict']} |")
    L += ["", "Undefined statistics (for example, a profit factor before any losing trade) are shown as n/a, never as 0.", "",
          "## Evaluation plan (fixed now, before any forward result)", "",
          "* Minimum: 90 days **and** 30 closed trades per account; until then the verdict is INCONCLUSIVE.",
          "* Compare the realised mean trade return with the development walk-forward mean of the same strategy (one-sided "
          "bootstrap test of 'forward mean >= 0' and of 'forward mean is not below 50% of the development mean').",
          "* Report execution quality against the research simulator for the same candles (entries matched, exit reasons).",
          "* A good forward result can only justify a request for the owner's authorization to open the locked holdout "
          "for that frozen strategy, or a new pre-registered validation. It never directly enables real money.", "",
          "## Operational events", ""]
    for k, v in led.items():
        for ev in v.get("events", []):
            L.append(f"* {k} {ev['ts']} {ev['kind']}: {ev['message']}")
    if not any(v.get("events") for v in led.values()):
        L.append("* none recorded")
    (ROOT / "reports" / "FORWARD_EXPERIMENTS.md").write_text("\n".join(L) + "\n")
    print("wrote reports/FORWARD_EXPERIMENTS.md")


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sub.add_parser("report")
    sub.add_parser("markdown")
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
    elif a.cmd == "markdown":
        markdown()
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
