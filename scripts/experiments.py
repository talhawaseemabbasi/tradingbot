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
    import json

    L = ["# Forward (prospective) experiments", "",
         f"Status generated {s['generated_at']} by `scripts/experiments.py markdown` (regenerate any time; daily snapshots in "
         "`reports/research_v3/forward_daily.jsonl`).", "",
         "**Evidence label: experimental paper.** These are research accounts with simulated fills on live market data, "
         "100 USDT virtual each. They do **not** count as approved production validation, they never promote a strategy "
         "automatically, and early results are statistically meaningless. The evaluation rules are pre-registered in "
         "`config/prospective_v4.json` (human-readable: `reports/PROSPECTIVE_VALIDATION_PROTOCOL.md`; registry: "
         "`reports/EXPERIMENT_REGISTRY.json`).", "",
         "## Design", "",
         "* Five separate Freqtrade dry-run bots (`tradebot-exp-*` containers). Each has its own trade DB, risk state, risk "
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
           "EXP_ADAPT4H_v1": "V2 ADAPTIVE@4h: regime-gated union of last-block configs; failed Holm and DSR",
           "EXP_BO4H_V3_v1": "V3 BO_V3@4h (added in V4): Holm-significant on both evaluation paths (corrected p 0.030, PF 2.80, "
                             "DD 3.6% via Freqtrade) but INCONCLUSIVE: 143 trades < 200 and DSR fails. Different rule from "
                             "EXP_BO4H_v1 (C3 breakout: 2xATR stop, Donchian-half exit, ATR filter)"}
    for e in s["experiments"]:
        strat = "; ".join(f"{x['family']} {x['tf']} {x['params']}" + (f" regimes {x['allowed_regimes']}" if x["allowed_regimes"] else "")
                          for x in e["strategies"])
        L.append(f"| {e['experiment_id']} | {strat} | {why.get(e['experiment_id'], '')} | {e['started_at']} | `{(e['config_hash'] or '')[:12]}` |")
    L += ["", "## Current status (SIMULATED)", "",
          "Equity is TOTAL equity (virtual balance + realized + unrealized). Freqtrade keeps 1% of the balance in reserve "
          "(`tradable_balance_ratio` 0.99); the reserve is part of equity, not a loss.", "",
          "| experiment | status | days | closed / open | total equity (reserve) | net P&L USDT | fees | win rate | PF | max DD | "
          "downtime h | coverage | next checkpoint | validation status |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for e in s["experiments"]:
        nc = e.get("next_checkpoint") or {}
        L.append(f"| {e['experiment_id']} | {e['status']} | {num(e['days_elapsed'])} | {e['closed_trades']} / {len(e['open_positions'])} | "
                 f"{num(e['equity'])} ({num(e['reserved_usdt'])}) | {num(e['net_pnl_usdt'], 3)} | {num(e['fees_usdt'], 3)} | "
                 f"{pct(e['win_rate'])} | {num(e['profit_factor'])} | {pct(e['max_drawdown'])} | {num(e['downtime_hours'])} | "
                 f"{pct(e['decision_coverage'])} | {nc.get('id', 'n/a')} ({nc.get('due', '')}) | {e['validation_status']} |")
    L += ["", "n/a = unavailable: undefined, or below the pre-registered minimum sample (win rate, PF and expectancy need >= 10 "
          "closed trades; per-trade Sharpe >= 30; daily Sharpe >= 90 days and >= 20 trades). Never shown as 0.", ""]
    try:
        est = json.loads((ROOT / "reports" / "research_v4" / "time_to_evidence.json").read_text())["experiments"]
        proto = json.loads((ROOT / "config" / "prospective_v4.json").read_text())
        conf = proto["confirmatory_test"]["confirmatory_trades"]
        L += ["## How long until there is evidence? (ESTIMATES from development-period frequency, not results)", "",
              "| experiment | expected trades / month | trades by day 90 | months to 30 trades | confirmatory test at | years to it |",
              "|---|---|---|---|---|---|"]
        for eid, x in est.items():
            L.append(f"| {eid} | {x['expected_trades_per_month']} | ~{x['expected_closed_trades_by_day_90']:.0f} | "
                     f"{x['months_to_30_trades']} | {conf.get(eid)} trades | ~{conf.get(eid, 200) / x['expected_trades_per_month'] / 12:.1f} |")
        L += ["", "90 days will produce only a handful of trades per account; day 90 is an operational review, not an approval "
              "date, and 30 trades is only a first look (non-binding futility check). See PROSPECTIVE_VALIDATION_PROTOCOL.md.", ""]
    except (OSError, KeyError, ValueError) as exc:
        L += [f"(time-to-evidence estimates unavailable: {type(exc).__name__})", ""]
    L += ["## Evaluation plan", "",
          "Pre-registered in `config/prospective_v4.json` (prospective-v4.1, commit 4ed335e), before EXP_BO4H_V3_v1 started "
          "and while every account had 0 closed trades:",
          "* exactly **one** confirmatory test per account (one-sided block bootstrap, alpha 0.01 = 0.05 / 5 accounts), at a "
          "pre-registered, power-based trade count (>= 200) and >= 90 days; no interim p-values;",
          "* non-binding futility looks at 30 / 60 / 120 / 200 trades and day 90 (they can only argue against a strategy);",
          "* financial acceptance at the confirmatory checkpoint: PF >= 1.5, max DD <= 10%, positive after doubled fees, pairs "
          "and quarters positive, uptime and coverage >= 95%;",
          "* a forward PASS never approves a strategy; it can only support a request for an owner-authorized approval protocol.", "",
          "*Superseded (V3, never applied, no forward trade existed when replaced; PROTOCOL_CHANGES #9):* evaluate at 90 days "
          "and 30 closed trades with a one-sided bootstrap test of 'forward mean >= 0' and 'not below 50% of the development "
          "mean'. Replaced because 30 trades gives far too little power and two tests per account without correction.", "",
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
