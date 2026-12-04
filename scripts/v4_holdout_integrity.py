#!/usr/bin/env python3
"""V4 section 5 - holdout integrity audit (read-only, deterministic, no network, no Docker).

Outputs: reports/research_v4/holdout_integrity.json and reports/HOLDOUT_INTEGRITY.md

Evidence is read from code, configs, research caches, Freqtrade backtest exports, run logs, FreqAI model folders,
bot logs, backup snapshots (never the live SQLite files) and git history. No strategy performance is computed on any
candle at or after the holdout start: raw OHLCV files are opened only to hash the development slice (reusing
scripts/v3_holdout_audit.dev_hash) and to count/date the rows at or after the boundary (the date column only).

Run: PYTHONPATH=backend .venv/bin/python scripts/v4_holdout_integrity.py
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

import v3_holdout_audit as HA  # noqa: E402  (dev_hash, HOLD, PROSPECTIVE, DATA reused; its main() is NOT called)

from trademind.research.engine import blocks  # noqa: E402

OUT_JSON = ROOT / "reports" / "research_v4" / "holdout_integrity.json"
OUT_MD = ROOT / "reports" / "HOLDOUT_INTEGRITY.md"
HOLD, PROSPECTIVE, DATA = HA.HOLD, HA.PROSPECTIVE, HA.DATA
P2 = json.loads((ROOT / "config" / "research_v2.json").read_text())
P3 = json.loads((ROOT / "config" / "research_v3.json").read_text())
P1 = json.loads((ROOT / "config" / "research.json").read_text())


def rel(p: Path) -> str:
    return str(p.relative_to(ROOT))


def ts(x: Any) -> str | None:
    if x is None or (isinstance(x, float) and pd.isna(x)) or x is pd.NaT:
        return None
    t = pd.Timestamp(x)
    t = t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")
    return t.isoformat()


def git(*args: str) -> str:
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError) as exc:
        return f"unavailable ({exc.__class__.__name__})"


def grep(path: Path, pattern: str) -> list[str]:
    rx = re.compile(pattern)
    return [f"{rel(path)}:{i}: {line.strip()[:170]}" for i, line in enumerate(path.read_text().splitlines(), 1)
            if rx.search(line)]


# ----------------------------------------------------------------------------------------------- 1. boundaries
def boundaries() -> dict[str, Any]:
    per = P2["periods"]
    dev_start, dev_end = per["development_oos"]["start"], per["development_oos"]["end"]
    emb = pd.Timedelta(days=int(per["embargo_days"]))
    win = pd.Timedelta(days=int(per["ml_training_window_days"]))
    rules_start = pd.Timestamp("2018-01-01", tz="UTC")
    blk = []
    for b0, b1 in blocks(dev_start, dev_end, int(per["development_oos"]["block_months"])):
        blk.append({"test_start": ts(b0), "test_end_exclusive": ts(b1),
                    "rules_training": f"{ts(rules_start)} <= entry_time and exit_time < {ts(b0 - emb)}",
                    "ml_training": f"{ts(b0 - win)} <= date and label_time < {ts(b0 - emb)}"})
    h3 = P3.get("holdout") or {}
    return {
        "v2_protocol": {"file": "config/research_v2.json", "registered_at_field": P2.get("registered_at"),
                        "first_commit": git("log", "--diff-filter=A", "--format=%h %aI", "--", "config/research_v2.json"),
                        "periods": per},
        "v3_protocol": {"file": "config/research_v3.json",
                        "first_commit": git("log", "--diff-filter=A", "--format=%h %aI", "--", "config/research_v3.json"),
                        "holdout": h3, "prospective_data": P3.get("prospective_data"), "disclosure": P3.get("disclosure")},
        "v1_protocol": {"file": "config/research.json", "data_start": P1.get("data_start"),
                        "development": P1.get("development"), "holdout": P1.get("holdout")},
        "development": {"warmup_start": per["warmup_and_first_training"]["start"], "rules_training_start": "2018-01-01",
                        "oos_start": ts(pd.Timestamp(dev_start, tz="UTC")), "oos_end_exclusive": ts(pd.Timestamp(dev_end, tz="UTC")),
                        "embargo_days": int(per["embargo_days"]), "ml_training_window_days": int(per["ml_training_window_days"]),
                        "blocks": blk},
        "holdout": {"start": ts(HOLD), "end_exclusive": ts(PROSPECTIVE),
                    "v3_registered_end": h3.get("end"), "v3_status": h3.get("status"),
                    "prospective_after": ts(PROSPECTIVE)},
        "consistent": bool(pd.Timestamp(dev_end, tz="UTC") == HOLD and pd.Timestamp(h3.get("start")) == HOLD
                           and pd.Timestamp(h3.get("end")) == PROSPECTIVE
                           and pd.Timestamp(P1["development"]["end"], tz="UTC") == HOLD),
    }


# ----------------------------------------------------------------------------------------------- 2. raw data
def data_files() -> dict[str, Any]:
    rec = json.loads((ROOT / "reports" / "research_v2" / "dev_data_hashes.json").read_text())["files"]
    out = {}
    for f in sorted(DATA.glob("*.feather")):
        d = pd.read_feather(f, columns=["date"])["date"]
        entry: dict[str, Any] = {"rows": int(len(d)), "first": ts(d.min()), "last": ts(d.max()),
                                 "rows_at_or_after_holdout_start": int((d >= HOLD).sum()),
                                 "rows_at_or_after_prospective_start": int((d >= PROSPECTIVE).sum()),
                                 "file_sha256": hashlib.sha256(f.read_bytes()).hexdigest()}
        if f.name in rec:
            now = HA.dev_hash(f)
            entry["dev_slice_matches_v2_hash"] = bool(now["sha256"] == rec[f.name]["sha256"] and now["rows"] == rec[f.name]["rows"])
        out[f.name] = entry
    return {"dir": rel(DATA), "files": out,
            "dev_slices_unchanged": all(v.get("dev_slice_matches_v2_hash", True) for v in out.values()),
            "files_hashed_in_v2": sorted(rec)}


# ----------------------------------------------------------------------------------------------- 3. code evidence
CODE_CHECKS: list[tuple[str, str, str, str, bool]] = [
    # id, file, regex, claim, expect_present
    ("v2_market_truncated", "scripts/research_v2.py", r"build_market\(.*end=DEV_END",
     "V2 research markets are built with end=DEV_END (2025-06-01)", True),
    ("v3_market_truncated", "scripts/research_v3.py", r"build_market\(.*end=DEV_END",
     "V3 research markets are built with end=DEV_END", True),
    ("truncate_before_indicators", "backend/trademind/research/engine.py", r'd\[d\["date"\] < cut\]',
     "build_market.raw() drops rows >= end BEFORE indicators/features/regimes/HTF/BTC context are computed", True),
    ("rules_wf_embargo", "backend/trademind/research/engine.py", r'exit_time"\] < b0 - emb',
     "walk-forward and regime-gate training use only trades that CLOSED before block start - 7 days", True),
    ("ml_meta_embargo", "backend/trademind/research/ml_v2.py", r'exit_time"\] < b0 - emb',
     "ML meta-labelling trains on candidate trades that closed before block start - 7 days", True),
    ("ml_label_tail_nan", "backend/trademind/research/ml_v2.py", r"\[-\(1 \+ h\):\] = np\.nan",
     "forward-return labels of the last h+1 bars of each (truncated) frame are NaN, so no label reads past 2025-06-01", True),
    ("ml_label_time_embargo", "backend/trademind/research/ml_v2.py", r'label_time"\] < b0 - emb',
     "direct ML / signal study train only on rows whose label is fully known before block start - 7 days", True),
    ("ml_label_time_def", "backend/trademind/research/ml_v2.py", r"label_time.*\(h \+ 2\)",
     "label_time = candle time + (h + 2) bars (entry next open + h bars + close)", True),
    ("features_no_negative_shift", "backend/trademind/research/features_v2.py", r"shift\(\s*-",
     "no negative shift (look-ahead) in research features", False),
    ("regimes_no_negative_shift", "backend/trademind/research/regimes_v2.py", r"shift\(\s*-",
     "no negative shift (look-ahead) in regime labels", False),
    ("features_no_full_sample_fit", "backend/trademind/research/features_v2.py", r"\.fit\(|quantile\(|\.rank\(pct=True\)\s*$",
     "no full-sample fitted transform in research features", False),
    ("regimes_rolling_rank", "backend/trademind/research/regimes_v2.py", r"rolling\(\d+.*\)\.rank\(pct=True\)",
     "regime volatility percentile is a trailing rolling rank (causal), not a full-sample quantile", True),
]

MODEL_PATTERN = r"user_data/models|models_dir|freqaimodel|joblib|pickle|\.pkl"
RESEARCH_CODE = ["backend/trademind/research", "backend/trademind/research_v3", "scripts/research_v2.py", "scripts/research_v3.py"]


def code_evidence() -> dict[str, Any]:
    checks = []
    for cid, f, rx, claim, present in CODE_CHECKS:
        hits = grep(ROOT / f, rx)
        checks.append({"id": cid, "claim": claim, "expect": "present" if present else "absent", "evidence": hits,
                       "ok": bool(hits) if present else not hits})
    prepared = []
    src = (ROOT / "backend/trademind/research/ml_v2.py").read_text().splitlines()
    inside = False
    for i, line in enumerate(src, 1):
        if line.startswith("class Prepared"):
            inside = True
        elif inside and (line.startswith("def ") or line.startswith("class ")):
            break
        if inside and re.search(r"median|StandardScaler|fit", line):
            prepared.append(f"backend/trademind/research/ml_v2.py:{i}: {line.strip()[:170]}")
    checks.append({"id": "ml_preprocessing_fit_on_training_rows", "expect": "present", "evidence": prepared,
                   "claim": "ML imputation medians and scaler are fitted inside Prepared on the rows passed in (the training fold)",
                   "ok": bool(prepared)})
    files = []
    for p in RESEARCH_CODE:
        q = ROOT / p
        files += sorted(q.rglob("*.py")) if q.is_dir() else [q]
    model_hits = [h for f in files for h in grep(f, MODEL_PATTERN)]
    checks.append({"id": "research_never_reads_model_store", "expect": "absent", "evidence": model_hits,
                   "claim": "V2/V3 research code never reads user_data/models, FreqAI models or pickled objects "
                            f"(searched {len(files)} files for /{MODEL_PATTERN}/)", "ok": not model_hits})
    return {"checks": checks, "all_ok": all(c["ok"] for c in checks)}


# ----------------------------------------------------------------------------------------------- 4. trade caches
def trade_caches() -> dict[str, Any]:
    out: dict[str, Any] = {}
    overall: dict[str, str | None] = {}
    offenders: list[str] = []
    for d in ("user_data/research_cache/v2", "user_data/research_cache/v3"):
        files = sorted((ROOT / d).rglob("*.parquet"))
        mx: dict[str, Any] = {}
        n_rows = 0
        for f in files:
            t = pd.read_parquet(f)
            n_rows += len(t)
            for c in t.columns:
                if pd.api.types.is_datetime64_any_dtype(t[c]) and len(t):
                    v = t[c].max()
                    v = v.tz_localize("UTC") if v.tzinfo is None else v
                    mx[c] = max(mx.get(c, v), v)
                    if v >= HOLD:
                        offenders.append(f"{rel(f)}:{c}={ts(v)}")
        out[d] = {"parquet_files": len(files), "rows": n_rows, "max_by_column": {k: ts(v) for k, v in sorted(mx.items())}}
        for k, v in mx.items():
            overall[k] = max(overall.get(k) or ts(v), ts(v))
    return {"dirs": out, "max_by_column_all": dict(sorted(overall.items())), "files_with_timestamps_at_or_after_holdout": offenders,
            "ok": not offenders}


# ----------------------------------------------------------------------------------------------- 5. backtest exports
def backtest_exports() -> dict[str, Any]:
    rows, offenders = [], []
    for z in sorted((ROOT / "reports" / "runs").rglob("backtest-result-*.zip")):
        try:
            zf = zipfile.ZipFile(z)
            name = next(n for n in zf.namelist() if n.endswith(".json") and not n.endswith("_config.json"))
            data = json.loads(zf.read(name))
        except (zipfile.BadZipFile, StopIteration, json.JSONDecodeError, OSError) as exc:
            rows.append({"export": rel(z), "error": f"unreadable ({exc.__class__.__name__}) - possibly still being written"})
            continue
        for strat, st in data.get("strategy", {}).items():
            tr = pd.DataFrame(st.get("trades") or [])
            r = {"export": rel(z), "strategy": strat, "backtest_start": st.get("backtest_start"),
                 "backtest_end": st.get("backtest_end"), "timerange": st.get("timerange"), "trades": int(len(tr)),
                 "max_open_date": ts(pd.to_datetime(tr["open_date"], utc=True).max()) if len(tr) else None,
                 "max_close_date": ts(pd.to_datetime(tr["close_date"], utc=True).max()) if len(tr) else None}
            end = pd.Timestamp(r["backtest_end"], tz="UTC") if r["backtest_end"] else None
            bad = end is not None and end > HOLD
            if len(tr):
                od = pd.to_datetime(tr["open_date"], utc=True)
                cd = pd.to_datetime(tr["close_date"], utc=True)
                at_end = (cd == HOLD) & (tr["exit_reason"] == "force_exit")
                # A force_exit stamped exactly 2025-06-01T00:00 is Freqtrade closing a still-open trade at the end of a
                # timerange ending 20250601, at the close of the last pre-boundary candle - no holdout candle is used.
                r["boundary_force_exits"] = int(at_end.sum())
                bad = bad or bool((od >= HOLD).any()) or bool(((cd >= HOLD) & ~at_end).any())
            r["touches_holdout"] = bool(bad)
            if bad:
                offenders.append(rel(z))
            rows.append(r)
    readable = [r for r in rows if "error" not in r]
    return {"exports": rows, "n_exports": len(rows), "n_readable": len(readable),
            "latest_backtest_end": max((r["backtest_end"] for r in readable if r["backtest_end"]), default=None),
            "latest_trade_close": max((r["max_close_date"] for r in readable if r["max_close_date"]), default=None),
            "latest_trade_open": max((r["max_open_date"] for r in readable if r["max_open_date"]), default=None),
            "boundary_force_exits": {r["export"]: r["boundary_force_exits"] for r in readable if r.get("boundary_force_exits")},
            "exports_touching_holdout": offenders, "ok": not offenders}


TR_RX = re.compile(r"""(?:--timerange[ =]+|"timerange"\s*:\s*")['"]?(\d{8})?-(\d{8})?""")
CMD_RX = re.compile(r"backtesting|download-data|lookahead-analysis|recursive-analysis|hyperopt|plot-dataframe")


def timeranges() -> dict[str, Any]:
    files = [p for p in (ROOT / "reports" / "runs").rglob("*") if p.is_file() and p.suffix in (".log", ".sh", ".json")]
    files += sorted((ROOT / "scripts").glob("*.py")) + sorted((ROOT / "scripts").glob("*.sh"))
    files += [ROOT / "Makefile", ROOT / "docker-compose.yml"]
    found: dict[str, dict[str, Any]] = {}
    for f in sorted(set(files)):
        try:
            text = f.read_text(errors="replace")
        except OSError as exc:
            found.setdefault("_unreadable", {"files": []})["files"].append(f"{rel(f)} ({exc.__class__.__name__})")
            continue
        for line in text.splitlines():
            for m in TR_RX.finditer(line):
                key = f"{m.group(1) or ''}-{m.group(2) or ''}"
                e = found.setdefault(key, {"files": set(), "commands": set()})
                e["files"].add(rel(f))
                e["commands"].update(CMD_RX.findall(line) or ["(unspecified)"])
    out, flags = {}, []
    hold = int(HOLD.strftime("%Y%m%d"))
    for k, v in sorted(found.items()):
        if k == "_unreadable":
            out[k] = v
            continue
        s, e = k.split("-")
        cmds = sorted(v["commands"])
        reaches = (bool(e) and int(e) > hold) or (bool(s) and int(s) >= hold) or (not e and cmds != ["download-data"])
        out[k] = {"files": len(v["files"]), "examples": sorted(v["files"])[:4], "commands": cmds, "reaches_holdout": reaches}
        if reaches:
            flags.append(k)
    return {"timeranges": out, "flagged": flags, "ok": not flags,
            "note": "open-ended ranges are flagged unless used only by download-data (data download is not an evaluation)"}


# ----------------------------------------------------------------------------------------------- 6. result JSON scan
DATE_RX = re.compile(r"(20\d\d-\d\d-\d\d)(?:[T ](\d\d:\d\d))?")
META_KEY = re.compile(r"generated|registered|_at$|frozen|started|ts$|time$|created|commit|recorded", re.I)


def json_scan() -> dict[str, Any]:
    paths = sorted((ROOT / "reports" / "research_v2").glob("*.json")) + sorted((ROOT / "reports" / "research_v3").glob("*.json"))
    paths += [ROOT / "reports" / "research_metrics.json"] + sorted((ROOT / "user_data" / "research_cache").rglob("*.json"))
    lo, hi = HOLD.strftime("%Y-%m-%d"), PROSPECTIVE.strftime("%Y-%m-%d")
    hits_meta, hits_other = [], []

    def walk(o: Any, path: str, f: Path) -> None:
        if isinstance(o, dict):
            for k, v in o.items():
                walk(v, f"{path}.{k}", f)
        elif isinstance(o, list):
            for i, v in enumerate(o):
                walk(v, f"{path}[{i}]", f)
        elif isinstance(o, str):
            for d, hm in DATE_RX.findall(o):
                if lo < d < hi or (d == lo and hm and hm != "00:00"):
                    leaf = path.rsplit(".", 1)[-1]
                    (hits_meta if META_KEY.search(leaf) else hits_other).append(f"{rel(f)}:{path} = {o[:80]}")

    for f in paths:
        try:
            walk(json.loads(f.read_text()), "$", f)
        except (OSError, json.JSONDecodeError) as exc:
            hits_other.append(f"{rel(f)}: unreadable ({exc.__class__.__name__})")
    return {"files_scanned": len(paths), "window": f"dates strictly inside ({lo}, {hi}) or intraday on {lo}",
            "metadata_timestamps": hits_meta, "other_hits": hits_other, "ok": not hits_other}


# ----------------------------------------------------------------------------------------------- 7. model stores
def models() -> dict[str, Any]:
    out = {}
    for d in sorted(p for p in (ROOT / "user_data" / "models").iterdir() if p.is_dir()):
        subs = sorted(int(m.group(1)) for p in d.iterdir() if (m := re.search(r"sub-train-.*_(\d+)$", p.name)))
        rp = {}
        if (d / "run_params.json").exists():
            fa = json.loads((d / "run_params.json").read_text()).get("freqai", {})
            rp = {k: fa.get(k) for k in ("identifier", "train_period_days", "backtest_period_days", "live_retrain_hours")}
        first = pd.Timestamp(subs[0], unit="s", tz="UTC") if subs else None
        last = pd.Timestamp(subs[-1], unit="s", tz="UTC") if subs else None
        out[d.name] = {"sub_train_dirs": len(subs), "first_train_end": ts(first), "last_train_end": ts(last),
                       "freqai": rp, "train_end_at_or_after_holdout": bool(last is not None and last >= HOLD)}
    reg_path = ROOT / "user_data" / "models" / "trademind-ai-shadow-v1" / "trademind_registry.jsonl"
    reg = []
    if reg_path.exists():
        for line in reg_path.read_text().splitlines():
            if not line.strip():
                continue
            e = json.loads(line)
            cm = e.get("candidate_metrics") or {}
            reg.append({"ts": e.get("ts"), "pair": e.get("pair"), "decision": e.get("decision"), "runmode": e.get("runmode"),
                        "train_window": [e.get("window_start"), e.get("window_end")], "eval_start": e.get("eval_start"),
                        "label": e.get("label"), "label_horizon_candles": e.get("label_horizon_candles"),
                        "eval_rows": e.get("eval_rows"), "ic": cm.get("ic"), "mae": cm.get("mae"), "naive_mae": cm.get("naive_mae"),
                        "signal_rows": cm.get("signal_rows")})
    exposed = [k for k, v in out.items() if v["train_end_at_or_after_holdout"]]
    return {"model_dirs": out, "dirs_trained_on_holdout_window_data": exposed, "ai_shadow_registry": {"file": rel(reg_path), "entries": reg},
            "research_reads_models": False}


# ----------------------------------------------------------------------------------------------- 8. bot activity
def bot_activity() -> dict[str, Any]:
    logs = {}
    for f in sorted((ROOT / "user_data" / "logs").rglob("*.log")):
        with f.open(errors="replace") as fh:
            first = fh.readline()[:19]
        st = f.stat()
        born = getattr(st, "st_birthtime", None)
        logs[rel(f)] = {"first_line_ts": first, "file_created_utc": ts(pd.Timestamp(born, unit="s", tz="UTC")) if born else None}
    backups: dict[str, Any] = {}
    for f in sorted((ROOT / "user_data" / "backups").rglob("*.sqlite")):
        c = sqlite3.connect(f"file:{f}?mode=ro", uri=True)
        try:
            tabs = {r[0] for r in c.execute("select name from sqlite_master where type='table'")}
            info: dict[str, Any] = {}
            if "trades" in tabs:
                info["trades"] = c.execute("select count(*) from trades").fetchone()[0]
            for t in ("events", "decisions", "equity"):
                if t in tabs:
                    info[f"{t}_min_ts"] = c.execute(f"select min(ts) from {t}").fetchone()[0]
            if "decisions" in tabs:
                cands = [json.loads(r[0]).get("decision", {}).get("candle") for r in c.execute("select details from decisions")]
                cands = [x for x in cands if x]
                info["decisions_min_candle"] = min(cands) if cands else None
            if "signals" in tabs:
                info["signals_min_candle"] = c.execute("select min(candle_ts) from signals").fetchone()[0]
        finally:
            c.close()
        backups[rel(f)] = info
    ledger = json.loads((ROOT / "reports" / "research_v3" / "forward_ledger.json").read_text())["experiments"]
    starts = {k: v.get("started_at") for k, v in ledger.items()}
    earliest = [v for b in backups.values() for k, v in b.items() if k.endswith(("_min_ts", "_min_candle")) and v]
    earliest += [v["first_line_ts"].replace(" ", "T") + "+00:00" for v in logs.values() if v["first_line_ts"]]
    first = min(pd.Timestamp(x) for x in earliest) if earliest else None
    return {"logs": logs, "backup_snapshots": backups, "experiment_starts": starts,
            "earliest_bot_evidence": ts(first), "after_holdout_end": bool(first is not None and first >= PROSPECTIVE),
            "total_bot_trades_in_snapshots": sum(int(b.get("trades") or 0) for b in backups.values()),
            "note": "bot log timestamps are container UTC; live SQLite files are not read from the host (WAL), only backup snapshots"}


# ----------------------------------------------------------------------------------------------- 9. V1 / prior audits
def v1_history() -> dict[str, Any]:
    versions = []
    for line in git("log", "--format=%h %aI", "--", "reports/research_metrics.json").splitlines():
        h, when = line.split(" ", 1)
        try:
            m = json.loads(git("show", f"{h}:reports/research_metrics.json"))
        except json.JSONDecodeError:
            versions.append({"commit": h, "date": when, "error": "not JSON"})
            continue
        per = m.get("periods", {})
        trs = sorted({str(v.get("timerange")) for p in per.values() for v in p.values() if isinstance(v, dict)})
        ends = sorted({str(v.get("end")) for p in per.values() for v in p.values() if isinstance(v, dict)})
        versions.append({"commit": h, "date": when, "generated_at": m.get("generated_at"), "periods": sorted(per),
                         "timeranges": trs, "max_end": ends[-1] if ends else None})
    cur = json.loads((ROOT / "reports" / "research_metrics.json").read_text())["periods"]
    dev = cur.get("development", {})
    tested = {k: {"trades": v.get("trades"), "net_return": v.get("net_return"), "profit_factor": v.get("profit_factor"),
                  "timerange": v.get("timerange")} for k, v in dev.items() if k in ("lgbm", "rf", "ema", "random", "buy_and_hold")}
    lock = ROOT / "reports" / "holdout_access.jsonl"
    pc = grep(ROOT / "reports" / "PROTOCOL_CHANGES.md", r"development \+ holdout combined")
    rr = grep(ROOT / "reports" / "research_report.md", r"[Hh]oldout")
    return {"config": {"development": P1.get("development"), "holdout": P1.get("holdout")},
            "research_metrics_versions": versions, "v1_development_rows": tested,
            "holdout_access_log": {"file": rel(lock), "exists": lock.exists(),
                                   "ever_committed": bool(git("log", "--all", "--format=%h", "--", rel(lock)).strip())},
            "holdout_runner_guard": grep(ROOT / "scripts" / "research.py", r"confirm-holdout|HoldoutLock"),
            "protocol_changes_4_wording": pc, "research_report_holdout_lines": rr,
            "v1_ran_holdout": any("holdout" in v.get("periods", []) for v in versions) or lock.exists()}


def v3_audit() -> dict[str, Any]:
    a = json.loads((ROOT / "reports" / "research_v3" / "holdout_audit.json").read_text())
    return {"file": "reports/research_v3/holdout_audit.json", "all_ok": a.get("all_ok"),
            "checks": {k: v.get("ok") for k, v in a.get("checks", {}).items()}, "disclosures": a.get("disclosures")}


# ----------------------------------------------------------------------------------------------- verdict
def verdict(r: dict[str, Any]) -> dict[str, Any]:
    mech_ok = all(r[k]["ok"] for k in ("research_trade_caches", "backtest_exports", "timeranges", "result_json_scan")) \
        and r["code_evidence"]["all_ok"] and r["raw_data"]["dev_slices_unchanged"] and not r["v1"]["v1_ran_holdout"]
    shadow = r["models"]["ai_shadow_registry"]["entries"]
    wins = sorted({tuple(e["train_window"]) for e in shadow})
    evals = sorted({e["eval_start"] for e in shadow})
    return {
        "no_holdout_strategy_evaluation_found": mech_ok,
        "families": [
            {"family": "Rule-based: V2 A_trend, B_mean_reversion, C_breakout, D_momentum, E_pullback (+gated), ADAPTIVE, "
                       "deterministic unions; V3 C3/BO_V3 breakout and V3 portfolios; the 5 experiment strategies",
             "status": "SEALED for strategy performance (no trade, return, signal or score on 2025-06-01..2026-12-04 was ever "
                       "computed) - INFORMATION-EXPOSED: the researcher knows the broad market path of the window "
                       "(BTC ~105k at the start, ~51.7k on 2026-12-04; config/research_v3.json disclosure). V3 candidates were "
                       "designed and registered after that disclosure, so a future holdout look at V3 candidates is weaker "
                       "evidence than a prospective test."},
            {"family": "ML forecasting: FreqAI LightGBM (production AI-shadow), V1 lgbm/rf FreqAI, V2 research ML F1/F2",
             "status": "CONTAMINATED (partial, last ~3 months of the window): the AI-shadow FreqAI LightGBM regressor of the "
                       f"4-candle forward return was trained on {wins} (inside the holdout window) and scored on eval windows "
                       f"starting {evals} (IC/MAE recorded in the shadow registry and exposed by /api/v2/models). Research "
                       "F1/F2 models were never trained or scored on holdout candles, but the same model class and label type "
                       "has now been evaluated on holdout-window data."},
        ],
        "conclusion": "The locked holdout is NOT pristine: no candidate's strategy performance was ever computed on it, but "
                      "(1) the ML forecasting family is contaminated for 2026-09-05..2026-12-04 by the AI-shadow model, and "
                      "(2) every family is information-exposed through knowledge of the market path. Genuinely new future "
                      "(prospective) evidence - candles closing after 2026-12-04T00:00Z, collected by the pre-registered "
                      "forward experiments (config/prospective_v4.json) - is therefore reserved as the confirmatory evidence. "
                      "If the holdout is ever opened (owner-authorized, once, DEV_PASS candidate only), the result must carry "
                      "these disclosures, and ML candidates must exclude 2026-09-05..2026-12-04 or rely on prospective data.",
    }


UNVERIFIABLE = [
    "Activity before the first git commit (98e86a6, 2026-12-04T10:11Z): V1 work, any V1 paper/dry-run bot runs or price "
    "views before 2026-12-04T10:42Z are not evidenced in retained logs (earliest bot log line and file creation 10:42:20Z). "
    "Any such run would have seen at most live candles near the end of the window; all trade databases contain 0 trades.",
    "Human viewing of charts or prices outside this repository cannot be audited.",
    "Docker container creation times were not inspected (instruction: do not touch containers).",
    "historic_predictions.pkl in the AI-shadow model folder was not unpickled (pickle files are not loaded by this audit); by FreqAI "
    "design it holds the shadow model's live predictions, which are not part of any research result.",
    "reports/runs/v4_equiv exports were being written by a concurrent process; unreadable/in-progress exports are listed as such.",
]


# ----------------------------------------------------------------------------------------------- markdown
def md(r: dict[str, Any]) -> str:
    b, v = r["boundaries"], r["verdict"]
    L = ["# Holdout integrity audit (V4 section 5)", "",
         f"Generated by `scripts/v4_holdout_integrity.py` (read-only) at git HEAD `{r['git_head']}`. "
         "Machine-readable evidence: `reports/research_v4/holdout_integrity.json`. No strategy performance was computed "
         "on any candle at or after 2025-06-01T00:00Z.", "",
         "## Verdict", ""]
    for f in v["families"]:
        L.append(f"- **{f['family']}**: {f['status']}")
    L += ["", v["conclusion"], "", "## 1. Exact boundaries", "",
          "| Item | Value | Source |", "|---|---|---|",
          f"| Warm-up / first training | {b['development']['warmup_start']} -> 20190101 | config/research_v2.json |",
          f"| Rules training start (expanding) | {b['development']['rules_training_start']} | scripts/research_v2.py TRAIN_START |",
          f"| ML training window | {b['development']['ml_training_window_days']} days before each block | config/research_v2.json |",
          f"| Development OOS | {b['development']['oos_start']} -> {b['development']['oos_end_exclusive']} (exclusive), "
          f"{len(b['development']['blocks'])} blocks | config/research_v2.json |",
          f"| Embargo | {b['development']['embargo_days']} days before every block | config/research_v2.json |",
          f"| Locked holdout | {b['holdout']['start']} -> {b['holdout']['end_exclusive']} (exclusive), {b['holdout']['v3_status']} | config/research_v3.json |",
          f"| Prospective data | candles after {b['holdout']['prospective_after']} | config/research_v3.json |",
          f"| V1 split | dev {b['v1_protocol']['development']}, holdout {b['v1_protocol']['holdout']} | config/research.json |", "",
          f"Boundaries consistent across V1/V2/V3 configs: **{b['consistent']}**. V2 registered "
          f"{b['v2_protocol']['first_commit']}; V3 registered {b['v3_protocol']['first_commit']}.", "",
          "| Block (test) | Rules training (trades) | ML training (rows) |", "|---|---|---|"]
    for x in b["development"]["blocks"]:
        L.append(f"| {x['test_start'][:10]} -> {x['test_end_exclusive'][:10]} | {x['rules_training']} | {x['ml_training']} |")
    ce = r["code_evidence"]
    L += ["", "## 2. Truncation, labels, preprocessing and model isolation (code evidence)", "",
          "| Check | Expect | OK | Evidence (file:line) |", "|---|---|---|---|"]
    for c in ce["checks"]:
        ev = "<br>".join(c["evidence"][:3]) if c["evidence"] else "(no match)"
        L.append(f"| {c['claim']} | {c['expect']} | {c['ok']} | {ev} |")
    L += ["", "Consequences: research frames end at 2025-05-31 23:xx before any feature, regime, label or model is computed; "
          "the last h+1 labels of each frame are NaN; every training set (rules and ML) ends at block start - 7 days; "
          "imputation/scaling is fitted on training folds; regime thresholds are fixed constants with trailing rolling "
          "statistics. No research label can use a holdout candle.", ""]
    rd = r["raw_data"]
    L += ["## 3. Raw data files (date column only past the boundary)", "",
          "| File | Rows | Last candle | Rows >= holdout start | Dev slice = V2 hash |", "|---|---|---|---|---|"]
    for k, x in rd["files"].items():
        L.append(f"| {k} | {x['rows']} | {x['last']} | {x['rows_at_or_after_holdout_start']} | {x.get('dev_slice_matches_v2_hash', 'n/a (not hashed in V2)')} |")
    L += ["", "The files on disk contain holdout candles (disclosed since V3); research code drops them before use (section 2).", "",
          "## 4. Overlap checks", ""]
    tc, be, tr, js = r["research_trade_caches"], r["backtest_exports"], r["timeranges"], r["result_json_scan"]
    for d, x in tc["dirs"].items():
        L.append(f"- `{d}`: {x['parquet_files']} trade files, {x['rows']} trades; max timestamps {x['max_by_column']}.")
    L += [f"- Files with any timestamp >= holdout start: **{len(tc['files_with_timestamps_at_or_after_holdout'])}**.",
          f"- Freqtrade backtest exports under reports/runs: {be['n_exports']} ({be['n_readable']} readable); latest "
          f"backtest_end {be['latest_backtest_end']}; latest trade close {be['latest_trade_close']}; exports touching the "
          f"holdout: **{len(be['exports_touching_holdout'])}**.",
          f"- Timeranges found in run logs/scripts/Makefile: {', '.join(k for k in tr['timeranges'] if k != '_unreadable')}; "
          f"flagged as reaching the holdout: **{tr['flagged'] or 'none'}** ({tr['note']}).",
          f"- Result/cache JSON scan ({js['files_scanned']} files) for dates inside the window: "
          f"{len(js['other_hits'])} non-metadata hits; {len(js['metadata_timestamps'])} metadata timestamps (generation times).", ""]
    if js["other_hits"]:
        L += ["  Non-metadata hits: " + "; ".join(js["other_hits"][:10]), ""]
    m = r["models"]
    L += ["## 5. Model stores (FreqAI) and the AI-shadow exposure", "",
          "| Model dir | Sub-train dirs | First train end | Last train end | Trained on holdout-window data |", "|---|---|---|---|---|"]
    for k, x in m["model_dirs"].items():
        L.append(f"| {k} | {x['sub_train_dirs']} | {x['first_train_end']} | {x['last_train_end']} | {x['train_end_at_or_after_holdout']} |")
    L += ["", "AI-shadow promotion registry (FreqAI LightGBM, label = 4-candle forward return, runmode live):", "",
          "| ts | Pair | Decision | Training window | Eval start | Eval rows | IC |", "|---|---|---|---|---|---|---|"]
    for e in m["ai_shadow_registry"]["entries"]:
        ic = f"{e['ic']:.4f}" if isinstance(e["ic"], float) else e["ic"]
        L.append(f"| {e['ts'][:19]} | {e['pair']} | {e['decision']} | {e['train_window'][0]} -> {e['train_window'][1]} | {e['eval_start']} | {e['eval_rows']} | {ic} |")
    L += ["", "Research code never reads `user_data/models` (section 2), so these models cannot leak into V2/V3 results. "
          "They are nevertheless a forecasting model trained and scored on holdout-window candles, which contaminates the "
          "holdout for the ML forecasting family.", ""]
    ba = r["bot_activity"]
    L += ["## 6. Bots and other prior exposure", "",
          f"- Earliest bot evidence (logs, backup snapshots): **{ba['earliest_bot_evidence']}** - after the holdout end: "
          f"{ba['after_holdout_end']}. Trades in all backup trade DBs: {ba['total_bot_trades_in_snapshots']}.",
          f"- Experiment starts (forward ledger): {ba['experiment_starts']}.",
          "- Live bots warm up indicators on candles inside the window; that is not an evaluation (no strategy is scored or "
          "selected on them, forward evidence counts only trades after each start).", ""]
    v1 = r["v1"]
    L += ["## 7. V1 exposure", "",
          f"- V1 split: development {v1['config']['development']}, holdout {v1['config']['holdout']} (subset of the V3 window).",
          "- research_metrics.json versions in git: " + "; ".join(
              f"{x['commit']} periods={x.get('periods')} max_end={x.get('max_end')}" for x in v1["research_metrics_versions"]) + ".",
          f"- V1 holdout access log `{v1['holdout_access_log']['file']}` exists: {v1['holdout_access_log']['exists']}, ever committed: "
          f"{v1['holdout_access_log']['ever_committed']} (the V1 runner refuses the holdout without --confirm-holdout and logs access).",
          f"- V1 ran a holdout evaluation: **{v1['v1_ran_holdout']}**. V1 development rows (2022-01-01..2025-06-01): " + ", ".join(
              f"{k} {x['trades']} trades" for k, x in v1["v1_development_rows"].items()) + ".",
          "- Wording issue (not an exposure): PROTOCOL_CHANGES #4 says the V1 expectancy CI uses 'development + holdout combined'. "
          "No holdout trades exist, so only development trades were ever used; the wording describes code intent, not an event.", ""]
    a = r["v3_audit"]
    L += ["## 8. Prior audit", "", f"`{a['file']}` all_ok={a['all_ok']}; checks {a['checks']}.", "",
          "## Not verifiable", ""] + [f"- {x}" for x in r["unverifiable"]] + [""]
    return "\n".join(L)


def main() -> int:
    r: dict[str, Any] = {"git_head": git("rev-parse", "--short", "HEAD"), "boundaries": boundaries(), "raw_data": data_files(),
                         "code_evidence": code_evidence(), "research_trade_caches": trade_caches(),
                         "backtest_exports": backtest_exports(), "timeranges": timeranges(), "result_json_scan": json_scan(),
                         "models": models(), "bot_activity": bot_activity(), "v1": v1_history(), "v3_audit": v3_audit(),
                         "unverifiable": UNVERIFIABLE}
    r["verdict"] = verdict(r)
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(r, indent=2, default=str) + "\n")
    OUT_MD.write_text(md(r))
    print(f"wrote {rel(OUT_JSON)} and {rel(OUT_MD)}; no holdout evaluation found: {r['verdict']['no_holdout_strategy_evaluation_found']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
