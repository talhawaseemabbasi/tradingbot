#!/usr/bin/env python3
"""TradeMind V3 research orchestrator - pre-registered in config/research_v3.json (committed before any V3 result).

  python scripts/research_v3.py research     # research-simulator side: BO_V3@1h/@4h walk-forward + 4 portfolios
  python scripts/research_v3.py ft-setup     # write Freqtrade walk-forward registries/configs (reports/runs/v3_ft/)
  (inside the container) bash reports/runs/v3_ft/run.sh   # Freqtrade production-path backtests
  python scripts/research_v3.py gates        # dual evaluation + parity gate + cumulative Holm (m=77) + DSR correction
  python scripts/research_v3.py report       # reports/BREAKOUT_RESEARCH_REPORT.md, PORTFOLIO_RESEARCH_REPORT.md

Development data is truncated at the holdout start (2025-06-01) before any indicator is computed; the holdout is
never loaded. Multiple testing is cumulative with V2 (71 recorded p-values + 6 V3 candidates).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

import research_v2 as R2  # noqa: E402  (V2 constants/classifier reused unchanged)

from trademind.decision import frozen_hash  # noqa: E402
from trademind.research import engine as E  # noqa: E402
from trademind.research.stats_v2 import holm, sharpe  # noqa: E402
from trademind.research.strategies_v2 import grid  # noqa: E402
from trademind.research_v3 import engine_v3 as V  # noqa: E402
from trademind.research_v3.strategies_v3 import grid_v3  # noqa: E402

P3 = json.loads((ROOT / "config" / "research_v3.json").read_text())
OUT = ROOT / "reports" / "research_v3"
CACHE = ROOT / "user_data" / "research_cache" / "v3"
V2C = R2.CACHE
COST, BLOCKS, EMB, TRAIN_START = R2.COST, R2.BLOCKS, R2.EMB, R2.TRAIN_START
DEV_START, DEV_END = R2.DEV_START, R2.DEV_END
assert DEV_END == "2025-06-01" and P3["holdout"]["start"].startswith(DEV_END), "development must end at the holdout start"
B3 = P3["multiple_testing"]["v3_bootstrap"]
BOOT3 = {"block": B3["block"], "n": B3["n"], "seed": B3["seed"]}
RB = R2.RB
FT_DIR = ROOT / "reports" / "runs" / "v3_ft"
TF_MIN = {"1h": 60, "4h": 240}
V2_MEMBERS = {"C_breakout@1h": ("C_breakout", "1h"), "C_breakout@4h": ("C_breakout", "4h"), "D_momentum@4h": ("D_momentum", "4h")}
_markets: dict[str, E.Market] = {}


def market(tf: str) -> E.Market:
    if tf not in _markets:
        t0 = time.time()
        _markets[tf] = E.build_market(tf, R2.PAIRS, R2.DATA, end=DEV_END)  # holdout candles never loaded
        print(f"  market {tf}: {sum(len(f) for f in _markets[tf].frames.values())} rows ({time.time() - t0:.0f}s)", flush=True)
    return _markets[tf]


def save(name: str, obj: Any) -> None:
    E.save_json(OUT / name, obj)


def load(name: str) -> Any:
    return json.loads((OUT / name).read_text())


def trades_path(cid: str) -> Path:
    return CACHE / "trades" / f"{R2.safe(cid)}.parquet"


def put_trades(cid: str, t: pd.DataFrame) -> None:
    trades_path(cid).parent.mkdir(parents=True, exist_ok=True)
    t.to_parquet(trades_path(cid))


def get_trades(cid: str) -> pd.DataFrame:
    if cid in V2_MEMBERS:
        return pd.read_parquet(V2C / "trades" / f"{R2.safe(cid)}.parquet")
    p = trades_path(cid)
    return pd.read_parquet(p) if p.exists() else pd.DataFrame()


def log(rec: dict[str, Any]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "experiment_log.jsonl").open("a") as fh:
        fh.write(json.dumps({"ts": E.now(), **rec}, default=str) + "\n")


# ----------------------------------------------------------------------------------------------- research side
def stage_breakout() -> dict[str, Any]:
    res = {}
    for tf in ("1h", "4h"):
        cid = f"BO_V3@{tf}"
        m = market(tf)
        cfgs = {c.key: c for c in grid_v3()}
        cfg_trades, stats = {}, []
        for key, cfg in cfgs.items():
            t = V.config_trades_v3(cfg, m, COST, key)
            cfg_trades[key] = t
            full = t[t["entry_time"] >= pd.Timestamp(DEV_START, tz="UTC")] if len(t) else t
            stats.append({"config": key, "tf": tf, "trades": int(len(full)),
                          "trade_sharpe": sharpe(full["r"].to_numpy()) if len(full) > 2 else None,
                          "expectancy_r": float(full["r"].mean()) if len(full) else None,
                          "profit_factor": E.profit_factor(full["r"].to_numpy()) if len(full) else None})
            log({"id": f"{key}@{tf}", "kind": "v3_config", "trades": int(len(full)), "expectancy_r": stats[-1]["expectancy_r"]})
        wf, sel = E.walk_forward(cfg_trades, BLOCKS, EMB, TRAIN_START)
        rnd = V.random_benchmark_v3(m, wf, cfgs, COST, RB["draws"], RB["seed"])
        put_trades(cid, wf)
        metrics = E.evaluate(wf, DEV_START, DEV_END, COST, BOOT3)
        res[cid] = {"id": cid, "kind": "v3_breakout_walk_forward", "tf": tf, "metrics": metrics, "selection": sel,
                    "random_means": rnd.tolist(), "config_stats": stats}
        log({"id": cid, "kind": "v3_candidate", "trades": metrics.get("trades"), "expectancy_r": metrics.get("expectancy_r"),
             "p_value": (metrics.get("bootstrap") or {}).get("p_value")})
        print(f"  {cid}: {metrics.get('trades')} OOS trades, expectancy_r={metrics.get('expectancy_r')}, "
              f"p={(metrics.get('bootstrap') or {}).get('p_value')}", flush=True)
    return res


def portfolio_members(spec: dict[str, Any]) -> list[str]:
    return list(spec["members"])


def member_cfg_lookup(member: str) -> tuple[E.Market, dict[str, Any], str]:
    if member in V2_MEMBERS:
        fam, tf = V2_MEMBERS[member]
        return market(tf), {c.key: c for c in grid(fam)}, "v2"
    tf = member.split("@")[1]
    return market(tf), {c.key: c for c in grid_v3()}, "v3"


def stage_portfolios() -> dict[str, Any]:
    res = {}
    for cid, spec in P3["candidates"].items():
        if spec["type"] != "portfolio":
            continue
        names = portfolio_members(spec)
        relmom = cid.endswith("RELMOM")
        member_trades = []
        for name in names:
            t = get_trades(name)
            if relmom and len(t):
                tf = name.split("@")[1]
                t = t[V.relative_momentum_mask(t, market(tf).frames)].reset_index(drop=True)
            member_trades.append((name, t))
        # pre-registered member order: 4h breakout > 4h momentum > 1h breakout (PORT_V3: BO_V3@4h > BO_V3@1h)
        order = {"C_breakout@4h": 0, "BO_V3@4h": 0, "D_momentum@4h": 1, "C_breakout@1h": 2, "BO_V3@1h": 2}
        member_trades.sort(key=lambda x: order[x[0]])
        port = V.combine_portfolio(member_trades)
        put_trades(cid, port)
        per_member = []
        for i, (name, _) in enumerate(member_trades):
            sub = port[port["member"] == name] if len(port) else port
            m, lookup, kind = member_cfg_lookup(name)
            fn = E.random_benchmark if kind == "v2" else V.random_benchmark_v3
            per_member.append((sub, fn(m, sub, lookup, COST, RB["draws"], RB["seed"] + 10 + i) if len(sub) else np.array([])))
        rnd = V.member_random_benchmark(per_member)
        metrics = E.evaluate(port, DEV_START, DEV_END, COST, BOOT3)
        corr = V.correlation_summary({n: t for n, t in member_trades}, DEV_START, DEV_END)
        sizes = {str(b): E.portfolio_sim(port, b, COST, dd_halt=None) for b in (50, 100, 250, 500, 1000, 5000)} if len(port) else {}
        res[cid] = {"id": cid, "kind": "v3_portfolio", "tf": "mixed", "members": [n for n, _ in member_trades],
                    "member_trades_offered": {n: int(len(t)) for n, t in member_trades},
                    "member_trades_taken": port["member"].value_counts().to_dict() if len(port) else {},
                    "metrics": metrics, "random_means": rnd.tolist(), "random_benchmark_note":
                    "count-weighted member-wise random entries (approximation; cross-member pair conflicts ignored)",
                    "correlation": corr, "account_sizes": sizes}
        log({"id": cid, "kind": "v3_candidate", "trades": metrics.get("trades"), "expectancy_r": metrics.get("expectancy_r"),
             "p_value": (metrics.get("bootstrap") or {}).get("p_value")})
        print(f"  {cid}: {metrics.get('trades')} trades, expectancy_r={metrics.get('expectancy_r')}, "
              f"p={(metrics.get('bootstrap') or {}).get('p_value')}", flush=True)
    return res


def cmd_research() -> None:
    t0 = time.time()
    res = stage_breakout()
    save("research_side.json", res)  # checkpoint: portfolios read BO_V3 trades from the cache
    res.update(stage_portfolios())
    save("research_side.json", res)
    print(f"research side done in {time.time() - t0:.0f}s")


# ----------------------------------------------------------------------------------------------- Freqtrade side
def _selection(member: str) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
    if member in V2_MEMBERS:
        fam, tf = V2_MEMBERS[member]
        sel = json.loads((V2C / "results" / f"{R2.safe(member)}.json").read_text())["selection"]
        return tf, sel, {c.key: c for c in grid(fam)}
    tf = member.split("@")[1]
    sel = load("research_side.json")[member]["selection"]
    return tf, sel, {c.key: c for c in grid_v3()}


def registry_entries(cid: str, members: list[str], relmom: bool) -> list[dict[str, Any]]:
    entries = []
    for name in members:
        tf, sel, lookup = _selection(name)
        for s in sel:
            if not s["selected"]:
                continue
            cfg = lookup[s["selected"]]
            params = {k: (list(v) if isinstance(v, tuple) else v) for k, v in cfg.params}
            e = {"id": f"{R2.safe(name).replace('@', '_').lower()}_{s['block_start'].replace('-', '')}",
                 "experiment_id": f"WF_{cid}", "version": "v1", "family": cfg.family, "tf": tf, "params": params,
                 "allowed_regimes": [], "relative_momentum": relmom,
                 "active_from": f"{s['block_start']}T00:00:00+00:00", "active_to": f"{s['block_end']}T00:00:00+00:00",
                 "mode": "experiment"}
            e["frozen_hash"] = frozen_hash(e)
            entries.append(e)
    return entries


def cmd_ft_setup() -> None:
    base_risk = json.loads((ROOT / "config" / "risk.example.json").read_text())
    lines = ["#!/usr/bin/env bash", "# V3 Freqtrade production-path walk-forward backtests (development period only).",
             "set -u", 'cd "$(dirname "$0")/../../.."']
    res = load("research_side.json")
    for cid, spec in P3["candidates"].items():
        members = spec["members"] if spec["type"] == "portfolio" else [cid]
        if cid not in res:
            continue
        order = {"C_breakout@4h": 0, "BO_V3@4h": 0, "D_momentum@4h": 1, "C_breakout@1h": 2, "BO_V3@1h": 2}
        members = sorted(members, key=lambda n: order[n])
        d = FT_DIR / R2.safe(cid)
        (d / "results").mkdir(parents=True, exist_ok=True)
        tfs = {n.split("@")[1] for n in members}
        max_stop = 0.05 if tfs == {"1h"} else 0.08
        risk = dict(base_risk, max_stop_frac=max_stop, max_drawdown_frac=0.5,
                    _comment=f"V3 dual evaluation {cid}: production paper limits; permanent drawdown halt removed for "
                             f"measurement (0.5); max stop {max_stop} (protocol: 5% 1h / 8% 4h).")
        reg = {"_comment": f"Walk-forward replay of {cid}: one entry per block with its selected config, active only in "
                           "that block. Generated by scripts/research_v3.py ft-setup.",
               "strategies": registry_entries(cid, members, cid.endswith("RELMOM"))}
        override = {"freqai": {"enabled": False}, "stoploss": -max_stop, "dry_run_wallet": 1000,
                    "trademind": {"strategy_registry": str((d / "registry.json").relative_to(ROOT)),
                                  "research_gates": "reports/research_v2/gates.json", "experiment_account": True,
                                  "risk_config": str((d / "risk.json").relative_to(ROOT)),
                                  "backtest_state_dir": "user_data/state/backtest"}}
        for n, c in (("risk.json", risk), ("registry.json", reg), ("override.json", override)):
            (d / n).write_text(json.dumps(c, indent=2) + "\n")
        rel = d.relative_to(ROOT)
        lines += [f'echo "[$(date -u +%H:%M:%S)] {cid} ({len(reg["strategies"])} block entries)"',
                  f"rm -f {rel}/results/backtest-result-*",
                  f"freqtrade backtesting --config config.paper.json --config {rel}/override.json --strategy TradeMindV2Strategy "
                  f"--timerange 20190101-20250601 --fee 0.0015 --export trades --export-directory {rel}/results --cache none "
                  f"> {rel}/backtest.log 2>&1", 'echo "    exit=$?"']
    (FT_DIR / "run.sh").write_text("\n".join(lines) + "\n")
    (FT_DIR / "run.sh").chmod(0o755)
    print(f"wrote {FT_DIR.relative_to(ROOT)}/run.sh")


def ft_trades(cid: str) -> pd.DataFrame | None:
    import report

    d = FT_DIR / R2.safe(cid) / "results"
    if not any(d.glob("backtest-result-*.zip")):
        return None
    t = report.load_export(d)["trades"].copy()
    return t


def ft_to_research_frame(cid: str, f: pd.DataFrame) -> pd.DataFrame:
    """Freqtrade trades in the research schema (sized returns at 0.5% risk, regime at the signal candle)."""
    reasons = {"stop_loss": "stop", "stoploss_on_exchange": "stop", "stop_gap_exit": "stop", "trailing_stop_loss": "stop",
               "strategy_exit_signal": "signal", "trailing_exit": "signal", "time_limit": "time", "force_exit": "end",
               "take_profit": "take_profit"}
    reg = json.loads((FT_DIR / R2.safe(cid) / "registry.json").read_text())["strategies"]
    tf_of = {e["id"]: e["tf"] for e in reg}
    out = pd.DataFrame({
        "pair": f["pair"], "entry_time": pd.to_datetime(f["open_date"], utc=True), "exit_time": pd.to_datetime(f["close_date"], utc=True),
        "entry_px": f["open_rate"], "exit_raw": f["close_rate"], "exit_px": f["close_rate"],
        # The per-trade stop the risk engine sized for (custom stop = open x (1 - stop)); initial_stop_loss_abs is the
        # static backstop (-5%/-8%) set before custom_stoploss runs (fix #8 in reports/PROTOCOL_CHANGES.md).
        "stop_frac": 1 - f["stop_loss_abs"] / f["open_rate"],
        "reason": f["exit_reason"].map(reasons).fillna(f["exit_reason"]), "ret_net": f["profit_ratio"],
        "tag": f["enter_tag"].str[3:], "tf": f["enter_tag"].str[3:].map(tf_of)})
    from trademind.research.simulator import sized_return

    out["r"] = sized_return(out["ret_net"], out["stop_frac"], COST.per_side)
    out["block"] = [str(b0.date()) for b0 in (max((b for b, _ in BLOCKS if b <= t), default=BLOCKS[0][0]) for t in out["entry_time"])]
    for col in ("gate", "vol", "strength"):
        vals = []
        for pair, tf, et in zip(out["pair"], out["tf"], out["entry_time"], strict=True):
            fr = market(tf or "4h").frames[pair]
            sig_date = et.floor(f"{TF_MIN.get(tf, 240)}min") - pd.Timedelta(minutes=TF_MIN.get(tf, 240))
            i = fr["date"].searchsorted(sig_date)
            vals.append(fr[f"reg_{col}"].iloc[i] if i < len(fr) and fr["date"].iloc[i] == sig_date else "unknown")
        out[col] = vals
    return out.sort_values("exit_time").reset_index(drop=True)


def parity(rs: pd.DataFrame, f: pd.DataFrame) -> dict[str, Any]:
    """Research entries matched by a Freqtrade entry on the same pair within one strategy bar; mean-return ratio."""
    matched = 0
    for pair, et, tf in zip(rs["pair"], rs["entry_time"], rs["tf"], strict=True):
        tol = pd.Timedelta(minutes=TF_MIN.get(tf, 240))
        g = f[(f["pair"] == pair)]
        if len(g) and ((g["entry_time"] - et).abs() <= tol).any():
            matched += 1
    r_mean, f_mean = float(rs["ret_net"].mean()), float(f["ret_net"].mean())
    share = matched / len(rs) if len(rs) else None
    ratio = f_mean / r_mean if r_mean > 0 else None
    g = P3["authoritative_evaluation"]
    passed = bool(share is not None and share >= 0.80 and ratio is not None and ratio >= 0.70)
    return {"research_trades": int(len(rs)), "freqtrade_trades": int(len(f)), "matched_within_one_bar": matched,
            "matched_share": share, "research_mean_ret": r_mean, "freqtrade_mean_ret": f_mean, "mean_ratio": ratio,
            "passed": passed, "rule": g["parity_gate"]}


# ----------------------------------------------------------------------------------------------- gates
MIN_TRIAL_TRADES = 30  # inherited V2 rule (PROTOCOL_CHANGES #7): only trials with >= 30 trades enter the dispersion


def v2_trials() -> tuple[list[float], list[int], dict[str, float | None]]:
    srs, ns = [], []
    for p in (V2C / "config_stats").glob("*.json"):
        c = json.loads(p.read_text())
        if c.get("trade_sharpe") is not None and (c.get("trades") or 0) >= MIN_TRIAL_TRADES:
            srs.append(c["trade_sharpe"])
            ns.append(int(c.get("trades") or 0))
    v2_p = {}
    gates = json.loads((ROOT / "reports" / "research_v2" / "gates.json").read_text())
    for cid in gates["candidates"]:
        r = json.loads((V2C / "results" / f"{R2.safe(cid)}.json").read_text())
        m = r["metrics"]
        v2_p[cid] = (m.get("bootstrap") or {}).get("p_value")
        if m.get("trade_sharpe") is not None and (m.get("trades") or 0) >= MIN_TRIAL_TRADES:
            srs.append(m["trade_sharpe"])
            ns.append(int(m.get("trades") or 0))
    return srs, ns, v2_p


def cmd_gates() -> None:
    g = R2.PROTO["gates"]
    res = load("research_side.json")
    srs, ns, v2_p = v2_trials()
    for r in res.values():
        for c in r.get("config_stats", []):
            if c.get("trade_sharpe") is not None and (c.get("trades") or 0) >= MIN_TRIAL_TRADES:
                srs.append(c["trade_sharpe"])
                ns.append(c["trades"])
    out: dict[str, Any] = {"generated_at": E.now(), "protocol": "config/research_v3.json", "candidates": {}}
    raw_p: dict[str, float | None] = dict(v2_p)
    ft_eval: dict[str, Any] = {}
    for cid, r in res.items():
        rs = get_trades(cid)
        f = ft_trades(cid)
        p_rs = (r["metrics"].get("bootstrap") or {}).get("p_value")
        if f is None:
            ft_eval[cid] = None
            raw_p[cid] = p_rs if p_rs is not None else None
            continue
        ff = ft_to_research_frame(cid, f)
        fm = E.evaluate(ff, DEV_START, DEV_END, COST, BOOT3)
        rs_tf = rs.assign(tf=rs["tf"]) if "tf" in rs else rs
        par = parity(rs_tf, ff)
        p_ft = (fm.get("bootstrap") or {}).get("p_value")
        ft_eval[cid] = {"metrics": fm, "parity": par, "trades": ff}
        raw_p[cid] = max(p for p in (p_rs, p_ft) if p is not None) if (p_rs is not None or p_ft is not None) else None
    assert len(raw_p) == P3["multiple_testing"]["m_total"], f"Holm family must have m={P3['multiple_testing']['m_total']}, got {len(raw_p)}"
    adj = holm(raw_p)
    tc = str(P3["trial_count_for_dsr"])  # registered as "263 (V2) + 32 (V3 grid) + 6 (V3 candidates) = 301"
    n_trials = int(tc.rsplit("=", 1)[-1])
    import re as _re

    assert n_trials == sum(int(x) for x in _re.findall(r"(\d+) \(", tc)), "trial count formula inconsistent"
    for cid, r in res.items():
        x = get_trades(cid)["r"].to_numpy()
        dsr = V.deflated_sharpe_v3(x, srs, ns, n_trials)
        c_rs = R2.classify(r, adj[cid], dsr, g, None)
        entry: dict[str, Any] = {"kind": r["kind"], "tf": r["tf"], "trades": r["metrics"].get("trades"),
                                 "expectancy_r": r["metrics"].get("expectancy_r"),
                                 "raw_p_research": (r["metrics"].get("bootstrap") or {}).get("p_value"),
                                 "raw_p_used": raw_p[cid], "holm_p": adj[cid], "research": c_rs}
        fe = ft_eval.get(cid)
        if fe is None:
            entry["freqtrade"] = None
            entry["status"] = "INCONCLUSIVE" if c_rs["status"] != "FAIL" else "FAIL"
            entry["status_note"] = "Freqtrade production-path evaluation missing"
        else:
            fx = fe["trades"]["r"].to_numpy()
            c_ft = R2.classify({"metrics": fe["metrics"], "random_means": r["random_means"]}, adj[cid],
                               V.deflated_sharpe_v3(fx, srs, ns, n_trials), g, None)
            entry["freqtrade"] = {**c_ft, "trades": fe["metrics"].get("trades"), "expectancy_r": fe["metrics"].get("expectancy_r"),
                                  "raw_p": (fe["metrics"].get("bootstrap") or {}).get("p_value"),
                                  "profit_factor": fe["metrics"].get("profit_factor"), "max_drawdown": fe["metrics"].get("max_drawdown")}
            entry["parity"] = fe["parity"]
            sts = {c_rs["status"], c_ft["status"]}
            if "FAIL" in sts or not fe["parity"]["passed"]:
                entry["status"] = "FAIL"
            elif sts == {"DEV_PASS"}:
                entry["status"] = "DEV_PASS"
            else:
                entry["status"] = "INCONCLUSIVE"
        out["candidates"][cid] = entry
        print(f"  {cid}: {entry['status']} (holm_p={adj[cid]})", flush=True)
    out["holm_family_size"] = len(raw_p)
    out["dev_pass"] = [k for k, v in out["candidates"].items() if v["status"] == "DEV_PASS"]
    out["overall"] = "DEV_PASS_CANDIDATES" if out["dev_pass"] else "NO_V3_CANDIDATE_PASSED_DEVELOPMENT"
    out["stop_rule"] = P3["stop_rule"] if not out["dev_pass"] else None
    out["holdout"] = "SEALED - not opened (requires a DEV_PASS candidate, frozen implementation AND explicit owner authorization)"
    save("results.json", out)


# ----------------------------------------------------------------------------------------------- reports
def _f(v: Any, nd: int = 2, pct: bool = False, bp: bool = False) -> str:
    if v is None or (isinstance(v, float) and not np.isfinite(v)):
        return "n/a"
    if bp:
        return f"{v * 1e4:.1f}"
    if pct:
        return f"{v * 100:.{nd}f}%"
    if isinstance(v, float):
        return f"{v:.{nd}g}" if abs(v) < 1e-3 else f"{v:.{nd}f}"
    return str(v)


def _failed(checks: dict[str, Any] | None) -> str:
    if not checks:
        return "n/a"
    bad = [k for k, v in checks.items() if v is False or v == "False"]
    return ", ".join(bad) if bad else "none"


def _cand_table(ids: list[str], res: dict[str, Any], gates: dict[str, Any]) -> list[str]:
    rows = ["| candidate | side | trades | expectancy (bp of equity/trade) | mean trade return | PF | max DD | raw p | DSR prob | failed gates |",
            "|---|---|---|---|---|---|---|---|---|---|"]
    for cid in ids:
        r, g = res[cid], gates["candidates"][cid]
        m = r["metrics"]
        rows.append(f"| {cid} | research | {m.get('trades')} | {_f(m.get('expectancy_r'), bp=True)} | {_f(m.get('expectancy_ret_net'), 2, pct=True)} | "
                    f"{_f(m.get('profit_factor'))} | {_f(m.get('max_drawdown'), 1, pct=True)} | {_f(g.get('raw_p_research'), 3)} | "
                    f"{_f((g['research'].get('dsr') or {}).get('dsr_prob'), 3)} | {_failed(g['research'].get('checks'))} |")
        ft = g.get("freqtrade")
        if ft:
            rows.append(f"| | Freqtrade | {ft.get('trades')} | {_f(ft.get('expectancy_r'), bp=True)} | "
                        f"{_f((g.get('parity') or {}).get('freqtrade_mean_ret'), 2, pct=True)} | {_f(ft.get('profit_factor'))} | "
                        f"{_f(ft.get('max_drawdown'), 1, pct=True)} | {_f(ft.get('raw_p'), 3)} | {_f((ft.get('dsr') or {}).get('dsr_prob'), 3)} | "
                        f"{_failed(ft.get('checks'))} |")
        else:
            rows.append("| | Freqtrade | not run | | | | | | | evaluation missing |")
    return rows


def _status_table(ids: list[str], gates: dict[str, Any]) -> list[str]:
    rows = ["| candidate | Holm p (m=77, larger raw p) | parity: entries matched | parity: mean ratio (FT/research) | parity gate | research status | Freqtrade status | **V3 status** |",
            "|---|---|---|---|---|---|---|---|"]
    for cid in ids:
        g = gates["candidates"][cid]
        par = g.get("parity") or {}
        rows.append(f"| {cid} | {_f(g.get('holm_p'), 3)} | {_f(par.get('matched_share'), 1, pct=True)} | {_f(par.get('mean_ratio'), 2)} | "
                    f"{'PASS' if par.get('passed') else 'FAIL' if par else 'n/a'} | {g['research']['status']} | "
                    f"{(g.get('freqtrade') or {}).get('status', 'n/a')} | **{g['status']}** |")
    return rows


def _breakdown(m: dict[str, Any]) -> list[str]:
    out = ["| regime (at signal) | trades | mean trade return |", "|---|---|---|"]
    out += [f"| {k} | {v['trades']} | {_f(v['expectancy_ret_net'], 2, pct=True)} |" for k, v in sorted(m.get("by_gate_regime", {}).items())]
    out += ["", "| pair | trades | expectancy (bp) |", "|---|---|---|"]
    out += [f"| {k} | {v['trades']} | {_f(v['expectancy_r'], bp=True)} |" for k, v in m.get("by_pair", {}).items()]
    out += ["", "| block | trades | net (sized) |", "|---|---|---|"]
    out += [f"| {k} | {v['trades']} | {_f(v['net'], 2, pct=True)} |" for k, v in sorted(m.get("by_block", {}).items())]
    out += ["", f"Exit reasons: {m.get('exit_reasons')}. Cost stress: 2x costs {_f(m.get('stress_2x_expectancy_r'), bp=True)} bp; "
            f"+10 bp slippage/side {_f(m.get('stress_slippage_expectancy_r'), bp=True)} bp; 30 bp stop slippage "
            f"{_f(m.get('stress_stop_slip_expectancy_r'), bp=True)} bp. Bootstrap 95% CI of expectancy: "
            f"[{_f((m.get('bootstrap') or {}).get('ci_lo'), bp=True)}, {_f((m.get('bootstrap') or {}).get('ci_hi'), bp=True)}] bp."]
    return out


def cmd_report() -> None:
    res, gates = load("research_side.json"), load("results.json")
    diag = json.loads((OUT / "diagnostics.json").read_text())
    bo = [c for c in ("BO_V3@1h", "BO_V3@4h") if c in res]
    L = ["# V3 breakout research report", "",
         f"Generated {E.now()} by `scripts/research_v3.py report`. Protocol: `reports/V3_RESEARCH_PROTOCOL.md` "
         "(pre-registered in `config/research_v3.json`, commit be20688). Development period 2019-01-01 to 2025-06-01 "
         "(walk-forward OOS). **The locked holdout was not used.** All figures are simulated: historical backtests are "
         "not evidence of future profit.", "",
         "## Verdict", ""]
    L += _status_table(bo, gates)
    L += ["", f"Overall: **{gates['overall']}**. " + (f"Stop rule applies: {gates['stop_rule']}" if gates.get("stop_rule") else ""), "",
          "## Research simulator vs Freqtrade production path", ""]
    L += _cand_table(bo, res, gates)
    L += ["", "Expectancy is the mean per-trade P&L as a fraction of equity at 0.5% risk sizing, in basis points. Mean "
          "trade return is the unsized net return per trade.", "",
          "## Comparison with the V2 breakout candidates (same development period)", "",
          "| candidate | trades | expectancy (bp) | raw p (10k) | Holm p (V2) | status (V2) |", "|---|---|---|---|---|---|"]
    v2g = json.loads((ROOT / "reports" / "research_v2" / "gates.json").read_text())["candidates"]
    for c in ("C_breakout@1h", "C_breakout@4h"):
        d = diag.get(c, {})
        L.append(f"| {c} (V2) | {v2g[c]['trades']} | {_f(v2g[c]['expectancy_r'], bp=True)} | {_f(d.get('raw_bootstrap_p_10000'), 3)} | {_f(v2g[c]['holm_p'], 3)} | {v2g[c]['status']} |")
    for tf in ("1h", "4h"):
        cid = f"BO_V3@{tf}"
        if cid not in res:
            continue
        r = res[cid]
        L += ["", f"## {cid}: details", "", "### Grid (full development history per config; this is the selection input, not OOS evidence)", "",
              "| config | trades | expectancy (bp) | PF | trade Sharpe |", "|---|---|---|---|---|"]
        for c in sorted(r["config_stats"], key=lambda c: c["config"]):
            L.append(f"| {c['config'].split('|')[1]} | {c['trades']} | {_f(c['expectancy_r'], bp=True)} | {_f(c['profit_factor'])} | {_f(c['trade_sharpe'], 3)} |")
        L += ["", "### Walk-forward selection (config chosen on training data only, applied to the next block)", "",
              "| block | selected | training score |", "|---|---|---|"]
        L += [f"| {s['block_start']} | {(s['selected'] or 'none (abstain)').split('|')[-1]} | {_f(s['train_score'], 3)} |" for s in r["selection"]]
        L += ["", "### OOS breakdown (research simulator)", ""] + _breakdown(r["metrics"])
    use = []
    for cid in bo:
        sel = [x["selected"] for x in res[cid]["selection"] if x["selected"]]
        def cnt(key: str, sel: list[str] = sel) -> int:
            return sum(key in k for k in sel)
        use.append(f"{cid}: higher-timeframe trend filter in {cnt('htf_trend=True')}/{len(sel)} selected blocks, quality filter "
                   f"{cnt('quality_filter=True')}/{len(sel)}, trailing exit {cnt('trailing_3atr')}/{len(sel)}")
    L += ["", "## Interpretation", "",
          "* How often walk-forward selection chose the V3 additions: " + "; ".join(use) + ". The quality filter was never "
          "chosen, and on 4h the plain Donchian rule dominated.",
          "* BO_V3@4h shows the strongest evidence so far (Holm-significant after 77 tests on both evaluation paths, PF about 2.8, "
          "drawdown under 4%). However, it has only 143 trades in 6.4 years and its per-trade Sharpe (0.27) is far below the "
          "deflated-Sharpe benchmark (0.53 after 301 trials). Its fixed settings (volume z 1.5, 2 x ATR stop) were also informed by "
          "V2 results on the same development data, which cumulative Holm only partly accounts for. It stays INCONCLUSIVE.",
          "* Passing requires every gate on both evaluation paths. A candidate that is profitable on average but fails the "
          "drawdown, sample-size, Holm, DSR or stability gates is **not** validated. No gate was changed after seeing these results.",
          "* Per the stop rule, no further grid points, families or filters are tried on the development data. Evidence "
          "can now only come from prospective (forward) experiments (`reports/FORWARD_EXPERIMENTS.md`)."]
    (ROOT / "reports" / "BREAKOUT_RESEARCH_REPORT.md").write_text("\n".join(L) + "\n")

    ports = [c for c, v in res.items() if v["kind"] == "v3_portfolio"]
    P = ["# V3 portfolio research report", "",
         f"Generated {E.now()} by `scripts/research_v3.py report`. Pre-registered portfolios (config/research_v3.json). "
         "Development period 2019-01-01 to 2025-06-01, walk-forward OOS trades of each member. **The holdout was not used.** "
         "Simulated results only.", "", "## Verdict", ""]
    P += _status_table(ports, gates)
    P += ["", "## Research vs Freqtrade", ""] + _cand_table(ports, res, gates)
    for cid in ports:
        r = res[cid]
        m = r["metrics"]
        P += ["", f"## {cid}", "", f"Members (priority order): {', '.join(r['members'])}. Trades offered by members: "
              f"{r['member_trades_offered']}; taken after conflicts/limits: {r['member_trades_taken']}.", "",
              "Daily P&L correlation between members (days with any P&L):", "",
              "| | " + " | ".join(r["correlation"]["daily_pnl_correlation"]) + " |",
              "|---|" + "---|" * len(r["correlation"]["daily_pnl_correlation"])]
        for a, row in r["correlation"]["daily_pnl_correlation"].items():
            P.append(f"| {a} | " + " | ".join(_f(v, 2) for v in row.values()) + " |")
        P += ["", f"Share of a member's trades overlapping a same-pair trade of another member: {r['correlation']['share_of_trades_overlapping_same_pair']}", "",
              f"Combined: {m.get('trades')} trades, expectancy {_f(m.get('expectancy_r'), bp=True)} bp/trade, PF {_f(m.get('profit_factor'))}, "
              f"max DD {_f(m.get('max_drawdown'), 1, pct=True)}, net {_f(m.get('net_return'), 1, pct=True)} over 6.4 years "
              f"(annualised {_f(m.get('annualized_return'), 1, pct=True)}), average capital per trade {_f(m.get('avg_capital_utilisation'), 1, pct=True)}, "
              f"pair-time exposure {_f(m.get('exposure_pair_time'), 1, pct=True)}, cost drag {_f(m.get('cost_drag_equity'), 1, pct=True)} of equity.", "",
              f"Random-entry benchmark: {r['random_benchmark_note']}.", "",
              "Account-size simulation (production limits incl. cooldown and daily loss; exchange minimum 5 USDT; lot rounding; "
              "no drawdown halt so the full path is visible):", "",
              "| start USDT | final equity | net | trades taken | skipped (reason: count) | max DD |", "|---|---|---|---|---|---|"]
        for b, s in r["account_sizes"].items():
            P.append(f"| {b} | {_f(s['final_equity'])} | {_f(s['net_return'], 1, pct=True)} | {s['trades_taken']} | {s['skipped']} | "
                     f"{_f(s['max_drawdown_realised'], 1, pct=True)} |")
        P += ["", "OOS breakdown:", ""] + _breakdown(m)
    P += ["", "## Interpretation", "",
          "* Combining weakly correlated members raises trade counts, but it also stacks drawdowns, and it does not change "
          "the multiple-testing burden. Each portfolio is one more tested hypothesis in the Holm family.",
          "* Small accounts (50–100 USDT) skip many trades because of the 5 USDT exchange minimum with wide 4h stops. The "
          "realised results then differ from the risk-sized research figures.",
          "* No portfolio is approved or traded. Portfolios are not run as forward experiments in V3 (members are, individually)."]
    (ROOT / "reports" / "PORTFOLIO_RESEARCH_REPORT.md").write_text("\n".join(P) + "\n")
    print("wrote reports/BREAKOUT_RESEARCH_REPORT.md, reports/PORTFOLIO_RESEARCH_REPORT.md")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["research", "ft-setup", "gates", "report"])
    a = ap.parse_args()
    {"research": cmd_research, "ft-setup": cmd_ft_setup, "gates": cmd_gates, "report": cmd_report}[a.cmd]()
    return 0


if __name__ == "__main__":
    sys.exit(main())
