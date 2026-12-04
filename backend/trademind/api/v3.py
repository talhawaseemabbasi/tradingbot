"""Read-only V3 endpoints: forward experiment accounts and an evidence-labelled strategy comparison.

Evidence labels (never mixed, never upgraded automatically):
  historical_backtest        historical research: development-period walk-forward (simulated)
  locked_holdout             the sealed 2025-06-01 -> 2026-12-04 period (not opened)
  experimental_shadow        signals logged by the paper bot, no positions
  experimental_paper         experiment accounts (Freqtrade dry-run, 100 USDT virtual each, simulated fills)
  approved_prospective_paper paper trading of an APPROVED strategy (none exists)
  exchange_testnet           Binance spot-testnet execution checks (exchange behaviour, not strategy performance)
  real_money                 live trading (locked; none)
Undefined metrics are null with a reason - nothing is estimated or filled in.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI

from trademind import experiments as X
from trademind.redact import redact_obj

EVIDENCE_LABELS = {
    "historical_backtest": "Historical research (development walk-forward backtest, simulated fills)",
    "locked_holdout": "Locked holdout (sealed, not opened)",
    "experimental_shadow": "Experimental shadow (signals only, no positions)",
    "experimental_paper": "Experimental paper trading (research account, simulated fills)",
    "approved_prospective_paper": "Approved paper trading",
    "exchange_testnet": "Exchange testnet (execution checks with test funds; not strategy performance)",
    "real_money": "Real-money trading",
}
STRATEGIES = [  # research candidate -> (shadow id in the paper bot, experiment account)
    ("C_breakout@1h", "Donchian breakout 1h", "c_breakout_1h", "EXP_BO1H_v1"),
    ("C_breakout@4h", "Donchian breakout 4h", "c_breakout_4h", "EXP_BO4H_v1"),
    ("D_momentum@4h", "Momentum 4h", "d_momentum_4h", "EXP_MOM4H_v1"),
    ("ADAPTIVE@4h", "Adaptive regime portfolio 4h", None, "EXP_ADAPT4H_v1"),
    ("BO_V3@4h", "V3 breakout 4h (C3)", None, "EXP_BO4H_V3_v1"),
]


def _read_json(p: Path) -> Any:
    try:
        return json.loads(p.read_text()) if p.exists() else None
    except Exception:
        return None


def _historical(cid: str, gates: dict[str, Any], v3: dict[str, Any]) -> dict[str, Any]:
    c = (gates.get("candidates") or {}).get(cid) or (v3.get("candidates") or {}).get(cid)
    if not c:
        return {"available": False, "reason": "not evaluated yet"}
    return {"available": True, "status": c.get("status"), "trades": c.get("trades"), "expectancy_r": c.get("expectancy_r"),
            "holm_p": c.get("holm_p"), "profit_factor": (c.get("metrics") or {}).get("profit_factor", c.get("profit_factor")),
            "checks": c.get("checks"), "source": "reports/research_v3/results.json" if cid in (v3.get("candidates") or {})
            else "reports/research_v2/gates.json"}


def _shadow_counts(state_dir: Path) -> dict[str, int] | None:
    db = state_dir / "risk_state.sqlite"
    if not db.exists():
        return None
    try:
        with sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5) as c:
            rows = c.execute("SELECT message FROM events WHERE kind = 'shadow_signal'").fetchall()
    except Exception:
        return None
    out: dict[str, int] = {}
    for (msg,) in rows:
        for _, _, sid, _ in STRATEGIES:
            if sid and sid in (msg or ""):
                out[sid] = out.get(sid, 0) + 1
    return out


def register_v3(app: FastAPI, settings: Any, auth: Any) -> None:
    root = settings.state_dir.parents[2] if len(settings.state_dir.parents) > 2 else Path.cwd()
    dep = [Depends(auth)]

    @app.get("/api/v3/experiments", dependencies=dep)
    def experiments() -> dict[str, Any]:
        return redact_obj({"mode": settings.mode, "labels": EVIDENCE_LABELS, **X.public(X.summary(root))})

    @app.get("/api/v3/comparison", dependencies=dep)
    def comparison() -> dict[str, Any]:
        gates = _read_json(root / "reports" / "research_v2" / "gates.json") or {}
        v3 = _read_json(root / "reports" / "research_v3" / "results.json") or {}
        exps = {e["experiment_id"]: e for e in X.summary(root)["experiments"]}
        shadow = _shadow_counts(settings.state_dir)
        tn = _read_json(root / "reports" / "testnet" / "testnet_check.json")
        testnet = ({"available": True, "all_passed": tn.get("all_passed"), "finished_at": tn.get("finished_at"),
                    "scope": "exchange execution behaviour with test funds - says nothing about strategy profitability"}
                   if tn else {"available": False, "reason": "testnet checks not run yet (needs owner-created testnet keys)"})
        holdout = {"available": False, "status": "SEALED - not opened",
                   "reason": "opened only for a frozen candidate that passes every development gate, with explicit owner authorization"}
        rows = []
        cids = [s[0] for s in STRATEGIES] + [c for c in (v3.get("candidates") or {}) if c not in {s[0] for s in STRATEGIES}]
        names = {s[0]: s[1] for s in STRATEGIES}
        for cid in cids:
            meta = next((s for s in STRATEGIES if s[0] == cid), (cid, cid, None, None))
            exp = exps.get(meta[3]) if meta[3] else None
            rows.append({
                "candidate": cid, "name": names.get(cid, cid),
                "historical_backtest": _historical(cid, gates, v3),
                "locked_holdout": holdout,
                "experimental_shadow": ({"available": shadow is not None, "shadow_id": meta[2],
                                         "signals_logged": (shadow or {}).get(meta[2], 0) if shadow is not None else None}
                                        if meta[2] else {"available": False, "reason": "not run as a shadow strategy"}),
                "experimental_paper": ({"available": True, **{k: exp.get(k) for k in (
                    "experiment_id", "status", "started_at", "days_elapsed", "days_remaining_to_minimum", "closed_trades",
                    "win_rate", "profit_factor", "realized_usdt", "net_pnl_usdt", "net_return", "equity", "max_drawdown",
                    "downtime_hours", "validation_status", "verdict", "unavailable")}} if exp else
                    {"available": False, "reason": "no experiment account"}),
                "approved_prospective_paper": {"available": False, "reason": "no strategy is approved for paper trading"},
                "exchange_testnet": testnet,
                "real_money": {"available": False, "reason": "live trading is locked (no strategy passed validation)"},
            })
        return redact_obj({"mode": settings.mode, "labels": EVIDENCE_LABELS, "rows": rows,
                           "note": "Each column is a different kind of evidence. Experimental results never count as "
                                   "approved production validation. Null = unavailable/undefined, never estimated."})
