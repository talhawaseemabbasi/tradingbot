"""Freeze the V3 forward (prospective) experiment accounts - config/research_v3.json "forward_experiments".

Writes, per experiment, config/experiments/<ID>/{registry.json, risk.json, override.json, MANIFEST.json}.
Each registry entry carries a SHA-256 frozen_hash over everything that defines its behaviour; the strategy
refuses an entry whose hash does not match (a changed experiment must become a new version, e.g. _v2).

  python scripts/v3_experiments.py build     # (re)write files; refuses to overwrite a frozen experiment that differs
  python scripts/v3_experiments.py verify    # check hashes / files (used by tests and `make experiments`)

EXP_BO4H_V3_v1 (added in V4, pre-registered in config/prospective_v4.json before it started) = the BO_V3@4h candidate's
walk-forward selection for the LAST development block (2025-01-01): C3_breakout n=20, Donchian-half exit, no
higher-timeframe filter, no quality filter (chosen in 9 of the last 10 blocks; training data ends before the holdout).
No regime gate (BO_V3 had none). This is NOT the V2 rule run by EXP_BO4H_v1 (C_breakout, 3xATR stop).

EXP_ADAPT4H_v1 = the V2 4h family configs selected for the LAST development block (2025-01-01), each restricted
to the regimes allowed for that block by the V2 rule (engine.regime_gate: >= 20 training trades and positive
mean in training trades closed before block start - 7 day embargo). Only pre-holdout data is used.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from trademind.decision import frozen_hash  # noqa: E402

EXP_DIR = ROOT / "config" / "experiments"
CACHE = ROOT / "user_data" / "research_cache" / "v2"
LAST_BLOCK = "2025-01-01"
EMBARGO_DAYS = 7
TRAIN_START = "2018-01-01"
MIN_REGIME_TRADES = 20
FAMILIES = ["A_trend", "B_mean_reversion", "C_breakout", "D_momentum", "E_pullback"]


def safe(s: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_.@+" else "_" for ch in s)


def parse_key(key: str) -> tuple[str, dict[str, Any]]:
    """'C_breakout|n=20,vz_min=1.5,stop_atr=3.0' -> ('C_breakout', {...}); handles tuple values like ema=(20, 50)."""
    fam, rest = key.split("|", 1)
    params: dict[str, Any] = {}
    i = 0
    while i < len(rest):
        eq = rest.index("=", i)
        name = rest[i:eq]
        j = eq + 1
        if rest[j] == "(":
            close = rest.index(")", j)
            val: Any = [int(x) for x in rest[j + 1:close].split(",")]
            i = close + 2
        else:
            comma = rest.find(",", j)
            raw = rest[j:] if comma < 0 else rest[j:comma]
            i = len(rest) if comma < 0 else comma + 1
            try:
                val = int(raw)
            except ValueError:
                try:
                    val = float(raw)
                except ValueError:
                    val = raw
        params[name] = val
    return fam, params


def last_block_allowed(fam: str, key: str, tf: str = "4h") -> list[str]:
    import pandas as pd

    t = pd.read_parquet(CACHE / "configs" / f"{safe(key)}@{tf}.parquet")
    b0 = pd.Timestamp(LAST_BLOCK, tz="UTC")
    tr = t[(t["entry_time"] >= pd.Timestamp(TRAIN_START, tz="UTC")) & (t["exit_time"] < b0 - pd.Timedelta(days=EMBARGO_DAYS))]
    stats = tr.groupby("gate")["r"].agg(["count", "mean"])
    return sorted(stats[(stats["count"] >= MIN_REGIME_TRADES) & (stats["mean"] > 0)].index)


def entry(exp_id: str, sid: str, family: str, tf: str, params: dict[str, Any], allowed: list[str], note: str) -> dict[str, Any]:
    e = {"id": sid, "experiment_id": exp_id, "version": exp_id.rsplit("_", 1)[-1], "family": family, "tf": tf,
         "params": params, "allowed_regimes": allowed, "relative_momentum": False, "active_from": None, "active_to": None,
         "mode": "experiment", "note": note}
    e["frozen_hash"] = frozen_hash(e)
    return e


def specs() -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {
        "EXP_BO1H_v1": {"tf": "1h", "entries": [entry("EXP_BO1H_v1", "exp_bo1h", "C_breakout", "1h",
                                                      {"n": 55, "vz_min": 1.5, "stop_atr": 2.0}, [],
                                                      "V2 latest walk-forward selection (C_breakout@1h)")]},
        "EXP_BO4H_v1": {"tf": "4h", "entries": [entry("EXP_BO4H_v1", "exp_bo4h", "C_breakout", "4h",
                                                      {"n": 20, "vz_min": 1.5, "stop_atr": 3.0}, [],
                                                      "V2 latest walk-forward selection (C_breakout@4h)")]},
        "EXP_MOM4H_v1": {"tf": "4h", "entries": [entry("EXP_MOM4H_v1", "exp_mom4h", "D_momentum", "4h",
                                                       {"roc_n": 48, "z_min": 2.0, "stop_atr": 3.0}, [],
                                                       "V2 latest walk-forward selection (D_momentum@4h)")]},
    }
    adapt = []
    for fam in FAMILIES:
        res = json.loads((CACHE / "results" / f"{fam}@4h+gated.json").read_text())
        sel = [s for s in res["selection"] if s["block_start"] == LAST_BLOCK]
        key = sel[0]["selected"] if sel else None
        if not key:
            continue
        f, params = parse_key(key)
        allowed = last_block_allowed(fam, key)
        if not allowed:
            continue  # no regime qualified in training -> the V2 adaptive rule takes no trades from this family
        adapt.append(entry("EXP_ADAPT4H_v1", f"exp_adapt4h_{fam.split('_')[0].lower()}", f, "4h", params, allowed,
                           f"ADAPTIVE@4h member: {key}, regimes allowed for block {LAST_BLOCK}"))
    out["EXP_ADAPT4H_v1"] = {"tf": "4h", "entries": adapt}
    out["EXP_BO4H_V3_v1"] = {"tf": "4h", "entries": [bo_v3_4h_last_block()]}
    return out


def bo_v3_4h_last_block() -> dict[str, Any]:
    sel = json.loads((ROOT / "reports" / "research_v3" / "research_side.json").read_text())["BO_V3@4h"]["selection"]
    key = next(s["selected"] for s in sel if s["block_start"] == LAST_BLOCK)
    fam, raw = key.split("|", 1)
    params: dict[str, Any] = {}
    for kv in raw.split(","):
        k, v = kv.split("=", 1)
        params[k] = int(v) if v.isdigit() else (v == "True") if v in ("True", "False") else v
    assert fam == "C3_breakout" and params == {"n": 20, "exit": "donchian_half", "htf_trend": False, "quality_filter": False}
    return entry("EXP_BO4H_V3_v1", "exp_bo4h_v3", fam, "4h", params, [],
                 f"BO_V3@4h walk-forward selection for the last development block {LAST_BLOCK}: {key}")


def base_risk() -> dict[str, Any]:
    return json.loads((ROOT / "config" / "risk.example.json").read_text())


def files_for(exp_id: str, spec: dict[str, Any]) -> dict[str, Any]:
    tf = spec["tf"]
    max_stop = 0.05 if tf == "1h" else 0.08
    risk = base_risk()
    risk["_comment"] = (f"EXPERIMENT ACCOUNT {exp_id} (V3 forward research, 100 USDT virtual). Identical to the production paper "
                        f"limits (risk per trade 0.5%, daily loss 2%, drawdown 10%, 3-loss cooldown) except max_stop_frac="
                        f"{max_stop}: the stop distance the strategy was researched with ({tf} stop bounds). Position size "
                        "shrinks accordingly, so the money at risk per trade is unchanged. Never used by the production bot.")
    risk["max_stop_frac"] = max_stop
    state = f"user_data/state/experiments/{exp_id}"
    override = {
        "_comment": f"Experiment account {exp_id}: separate Freqtrade dry-run bot, own DB/state/risk/registry. Research only.",
        "bot_name": f"trademind-{exp_id.lower()}",
        "dry_run": True,
        "dry_run_wallet": 100,
        "stoploss": -max_stop,
        "db_url": f"sqlite:///{state}/tradesv3.sqlite",
        "api_server": {"enabled": False},
        "telegram": {"enabled": False},
        "freqai": {"enabled": False},
        "trademind": {"state_dir": state, "experiment_account": True, "experiment_id": exp_id,
                      "risk_config": f"config/experiments/{exp_id}/risk.json",
                      "strategy_registry": f"config/experiments/{exp_id}/registry.json",
                      "research_gates": "reports/research_v2/gates.json", "notifications": False},
    }
    registry = {"_comment": f"FROZEN experiment registry for {exp_id}. Editing any field invalidates frozen_hash and the bot "
                            "refuses the entry; create a new version instead.", "strategies": spec["entries"]}
    return {"registry.json": registry, "risk.json": risk, "override.json": override}


def manifest(exp_id: str, files: dict[str, Any]) -> dict[str, Any]:
    digest = {n: hashlib.sha256(json.dumps(c, sort_keys=True).encode()).hexdigest() for n, c in files.items()}
    config_hash = hashlib.sha256(json.dumps(digest, sort_keys=True).encode()).hexdigest()
    return {"experiment_id": exp_id, "config_hash": config_hash, "file_hashes": digest,
            "entries": [{"id": e["id"], "frozen_hash": e["frozen_hash"], "family": e["family"], "tf": e["tf"],
                         "params": e["params"], "allowed_regimes": e["allowed_regimes"]}
                        for e in files["registry.json"]["strategies"]],
            "virtual_balance_usdt": 100, "min_days": 90, "evidence_label": "experimental paper",
            "counts_as_production_validation": False}


def build(force: bool = False) -> None:
    for exp_id, spec in specs().items():
        d = EXP_DIR / exp_id
        # Freqtrade opens its sqlite db_url before any strategy code runs: the state dir must exist before first start.
        (ROOT / "user_data" / "state" / "experiments" / exp_id).mkdir(parents=True, exist_ok=True)
        files = files_for(exp_id, spec)
        man = manifest(exp_id, files)
        old = d / "MANIFEST.json"
        if old.exists():
            prev = json.loads(old.read_text())
            if prev.get("config_hash") == man["config_hash"]:
                print(f"{exp_id}: unchanged ({man['config_hash'][:12]})")
                continue
            if not force:
                raise SystemExit(f"{exp_id}: frozen experiment differs from the new definition; create a new version instead")
        d.mkdir(parents=True, exist_ok=True)
        for name, content in files.items():
            (d / name).write_text(json.dumps(content, indent=2) + "\n")
        man["frozen_at"] = datetime.now(UTC).isoformat(timespec="seconds")
        (d / "MANIFEST.json").write_text(json.dumps(man, indent=2) + "\n")
        print(f"{exp_id}: frozen {len(spec['entries'])} strategy entr{'y' if len(spec['entries']) == 1 else 'ies'} "
              f"config_hash={man['config_hash'][:12]}")


def verify() -> list[str]:
    problems = []
    for d in sorted(EXP_DIR.glob("EXP_*")):
        man = json.loads((d / "MANIFEST.json").read_text())
        files = {n: json.loads((d / n).read_text()) for n in ("registry.json", "risk.json", "override.json")}
        if manifest(d.name, files)["config_hash"] != man["config_hash"]:
            problems.append(f"{d.name}: files changed after freezing")
        for e in files["registry.json"]["strategies"]:
            if e.get("frozen_hash") != frozen_hash(copy.deepcopy(e)):
                problems.append(f"{d.name}/{e['id']}: frozen_hash mismatch")
        o = files["override.json"]
        if not o.get("dry_run") or not o["trademind"].get("experiment_account"):
            problems.append(f"{d.name}: must be dry-run experiment account")
        if abs(o["stoploss"]) != files["risk.json"]["max_stop_frac"]:
            problems.append(f"{d.name}: stoploss != max_stop_frac")
    return problems


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["build", "verify"])
    ap.add_argument("--force", action="store_true", help="overwrite a frozen experiment (only before it has started)")
    a = ap.parse_args()
    if a.cmd == "build":
        build(a.force)
    probs = verify()
    print("verify:", probs or "OK")
    sys.exit(1 if probs else 0)
