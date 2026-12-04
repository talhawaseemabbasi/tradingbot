"""Operator CLI: emergency stop works, human-review actions refuse non-interactive use, live is refused."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from trademind.risk import killswitch
from trademind.risk.state import RiskStateStore

ROOT = Path(__file__).resolve().parents[1]


def make_root(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / "config").mkdir(parents=True)
    (root / "reports").mkdir()
    shutil.copy(ROOT / "config.paper.json", root / "config.paper.json")
    for f in ("risk.example.json", "research.json"):
        shutil.copy(ROOT / "config" / f, root / "config" / f)
    return root


def tm(root: Path, *args: str, stdin: str = "") -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "TRADEMIND_ROOT": str(root), "PYTHONPATH": str(ROOT / "backend")}
    env.pop("CI", None)
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "tm.py"), *args], input=stdin, text=True,
                          capture_output=True, env=env, cwd=root, timeout=120)


def test_kill_engages_persistent_switch_and_logs(tmp_path: Path) -> None:
    root = make_root(tmp_path)
    sd = root / "user_data" / "state" / "paper"
    RiskStateStore(sd / "risk_state.sqlite").close()
    r = tm(root, "kill", "--reason", "drill")
    assert r.returncode == 0 and "KILL SWITCH ENGAGED" in r.stdout
    assert killswitch.is_engaged(sd)
    store = RiskStateStore(sd / "risk_state.sqlite", read_only=True)
    assert store.query("SELECT kind FROM events")[0]["kind"] == "kill_switch_engaged"
    store.close()
    st = tm(root, "status")
    assert "ENGAGED - drill" in st.stdout


@pytest.mark.parametrize("cmd", [["unkill"], ["risk-reset", "max_drawdown"], ["resolve-intent", "abc"]])
def test_human_review_actions_refuse_non_interactive(tmp_path: Path, cmd: list[str]) -> None:
    root = make_root(tmp_path)
    sd = root / "user_data" / "state" / "paper"
    killswitch.engage(sd, "drill")
    store = RiskStateStore(sd / "risk_state.sqlite")
    store.set("halts", {"max_drawdown": {"requires_human": True}}, datetime.now(UTC))
    store.close()
    r = tm(root, *cmd, stdin="DISENGAGE PAPER\n")
    assert r.returncode != 0 and "interactive terminal" in (r.stdout + r.stderr)
    assert killswitch.is_engaged(sd)  # unchanged


def test_live_preflight_and_activation_refused_by_default(tmp_path: Path) -> None:
    root = make_root(tmp_path)
    r = tm(root, "--mode", "live", "live-preflight")
    assert r.returncode == 2 and "FAIL" in r.stdout
    a = tm(root, "--mode", "live", "live-activate")
    assert a.returncode == 2 and "refused" in a.stdout.lower()
    assert not (root / "user_data" / "state" / "live" / "ACTIVATION.json").exists()


def test_paper_report_detects_outages(tmp_path: Path) -> None:
    root = make_root(tmp_path)
    sd = root / "user_data" / "state" / "paper"
    store = RiskStateStore(sd / "risk_state.sqlite")
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    for i in range(0, 24 * 12):  # 1 day of 5-minute samples
        store.record_equity(t0 + timedelta(minutes=5 * i), 100.0, 0, 0, 0, 100.0, 0.0)
    for i in range(0, 24 * 12):  # 3-hour outage, then another day
        store.record_equity(t0 + timedelta(days=1, hours=3, minutes=5 * i), 100.0, 0, 0, 0, 100.0, 0.0)
    store.close()
    r = tm(root, "paper-report")
    assert r.returncode == 0
    ev = json.loads((root / "reports" / "paper_evidence.json").read_text())
    assert len(ev["outages_over_1h"]) == 1 and ev["continuous_days"] < 1.01 and ev["span_days"] > 2
