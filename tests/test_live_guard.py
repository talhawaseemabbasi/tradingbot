"""Live mode must not start by default, without a passing gate, without compliance evidence, via
CI/non-interactive input, after a risk shutdown, or with a config that differs from the approved one."""

from __future__ import annotations

import io
import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from trademind import live_guard as G
from trademind.risk import killswitch
from trademind.risk.state import RiskStateStore

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 4, tzinfo=UTC)
ENV = {k: "x" * 32 for k in G.REQUIRED_SECRET_ENV + G.REQUIRED_API_ENV}


def make_root(tmp_path: Path) -> Path:
    """A fully *valid* live setup in a temp dir; individual tests then break one thing."""
    root = tmp_path / "repo"
    (root / "config").mkdir(parents=True)
    (root / "reports").mkdir()
    shutil.copy(ROOT / "config" / "research.json", root / "config" / "research.json")
    cfg = json.loads((ROOT / "config.live.example.json").read_text())
    cfg["exchange"]["name"] = "examplex"
    cfg["available_capital"] = 50
    (root / "config.live.json").write_text(json.dumps(cfg))
    risk = json.loads((ROOT / "config" / "risk.example.json").read_text())
    risk.update(mode="live", live_max_capital=50, live_max_loss_tolerance=10)
    (root / "config" / "risk.live.json").write_text(json.dumps(risk))
    comp = json.loads((ROOT / "config" / "compliance.example.json").read_text())
    comp.update(exchange_id="examplex", legal_entity="Example Ltd", license_or_registration_reference="REG-123",
                license_status_source_url="https://regulator.example/register", license_status_as_verified="active",
                service_available_to_operator_residence=True, spot_api_trading_permitted=True,
                tax_and_reporting_obligations_reviewed_by_owner=True, verified_by_operator=True,
                operator_name="op", check_date=NOW.date().isoformat())
    comp["api_key_permissions_verified"] = {k: True for k in comp["api_key_permissions_verified"]}
    comp["supported_order_types_verified"] = {k: True for k in comp["supported_order_types_verified"]}
    (root / "config" / "compliance.json").write_text(json.dumps(comp))
    fp = G.code_fingerprint(root)
    (root / "reports" / "VALIDATION_GATE.json").write_text(json.dumps(
        {"verdicts": {"real_money_readiness": "PASS"}, "code_fingerprint": fp,
         "requirements": [{"id": i, "name": f"req{i}", "status": "PASS"} for i in range(1, 21)]}))
    (root / "reports" / "INDEPENDENT_REVIEW.json").write_text(json.dumps(
        {"verdict": "approved", "reviewer": "independent reviewer", "code_fingerprint": fp}))
    (root / "reports" / "paper_evidence.json").write_text(json.dumps({"continuous_days": 90, "unresolved_incidents": False}))
    (root / "reports" / "testnet").mkdir()
    (root / "reports" / "testnet" / "testnet_check.json").write_text(json.dumps(
        {"completed": True, "all_passed": True, "clock_mode": "real", "cleanup": {"status": "clean"},
         "checks": {k: {"ok": True} for k in G.REQUIRED_TESTNET_CHECKS}}))
    return root


def test_live_requires_a_complete_passing_testnet_run(tmp_path: Path) -> None:
    root = make_root(tmp_path)
    tn = root / "reports" / "testnet" / "testnet_check.json"
    tn.unlink()
    assert any("testnet execution checks not run" in f for f in G.preflight(root / "config.live.json", root, ENV, NOW).failures)
    checks = {k: {"ok": True} for k in G.REQUIRED_TESTNET_CHECKS if k != "journal_cancels_orphan_open_order"}
    tn.write_text(json.dumps({"completed": True, "all_passed": True, "checks": checks}))
    res = G.preflight(root / "config.live.json", root, ENV, NOW)
    assert not res.ok and any("journal_cancels_orphan_open_order" in f for f in res.failures)
    tn.write_text(json.dumps({"completed": False, "all_passed": False, "checks": {}}))
    assert not G.preflight(root / "config.live.json", root, ENV, NOW).ok


def test_valid_setup_passes(tmp_path: Path) -> None:
    root = make_root(tmp_path)
    res = G.preflight(root / "config.live.json", root, ENV, NOW)
    assert res.ok, res.failures


def test_default_repo_cannot_go_live() -> None:
    # Out of the box there is no config.live.json, no live risk config, no compliance record.
    res = G.preflight(ROOT / "config.live.json", ROOT, {}, NOW)
    assert not res.ok


def test_paper_config_is_not_accepted_as_live(tmp_path: Path) -> None:
    root = make_root(tmp_path)
    shutil.copy(ROOT / "config.paper.json", root / "config.live.json")
    res = G.preflight(root / "config.live.json", root, ENV, NOW)
    assert not res.ok and any("dry_run=false" in f for f in res.failures)


def test_example_template_fails_unmodified(tmp_path: Path) -> None:
    root = make_root(tmp_path)
    shutil.copy(ROOT / "config.live.example.json", root / "config.live.json")
    res = G.preflight(root / "config.live.json", root, ENV, NOW)
    assert not res.ok and any("exchange name" in f for f in res.failures)


@pytest.mark.parametrize("gate", [None, {"verdicts": {"real_money_readiness": "FAIL"}},
                                  {"verdicts": {"real_money_readiness": "INCONCLUSIVE"}},
                                  {"verdicts": {"real_money_readiness": "PASS"},
                                   "requirements": [{"id": 9, "name": "paper", "status": "PENDING"}]}])
def test_missing_or_failing_gate_blocks(tmp_path: Path, gate: dict | None) -> None:
    root = make_root(tmp_path)
    p = root / "reports" / "VALIDATION_GATE.json"
    if gate is None:
        p.unlink()
    else:
        p.write_text(json.dumps(gate))
    assert not G.preflight(root / "config.live.json", root, ENV, NOW).ok


def test_gate_for_different_code_blocks(tmp_path: Path) -> None:
    root = make_root(tmp_path)
    p = root / "reports" / "VALIDATION_GATE.json"
    g = json.loads(p.read_text())
    g["code_fingerprint"] = "other"
    p.write_text(json.dumps(g))
    res = G.preflight(root / "config.live.json", root, ENV, NOW)
    assert any("different code" in f for f in res.failures)


def test_missing_independent_review_blocks(tmp_path: Path) -> None:
    root = make_root(tmp_path)
    (root / "reports" / "INDEPENDENT_REVIEW.json").unlink()
    assert any("independent review" in f for f in G.preflight(root / "config.live.json", root, ENV, NOW).failures)


def test_activation_invalidated_by_code_or_risk_change(tmp_path: Path) -> None:
    root = make_root(tmp_path)
    res = G.preflight(root / "config.live.json", root, ENV, NOW)
    assert res.ok, res.failures
    cfg = json.loads((root / "config.live.json").read_text())
    sd = root / "state"
    G.write_activation(sd, res.evidence, "op", NOW)
    (root / "config" / "risk.live.json").write_text((root / "config" / "risk.live.json").read_text().replace("50", "51"))
    ok, msg = G.verify_and_consume_activation(sd, cfg, NOW, root=root)
    assert not ok and "changed since activation" in msg
    (root / "config" / "risk.live.json").write_text((root / "config" / "risk.live.json").read_text().replace("51", "50"))
    (root / "backend" / "trademind").mkdir(parents=True)
    (root / "backend" / "trademind" / "x.py").write_text("print(1)")
    ok, msg = G.verify_and_consume_activation(sd, cfg, NOW, root=root)
    assert not ok and "code changed" in msg


def test_missing_paper_evidence_blocks(tmp_path: Path) -> None:
    root = make_root(tmp_path)
    (root / "reports" / "paper_evidence.json").write_text(json.dumps({"continuous_days": 20}))
    assert not G.preflight(root / "config.live.json", root, ENV, NOW).ok


@pytest.mark.parametrize("mutate", [
    lambda c: c.update(verified_by_operator=False),
    lambda c: c.update(license_or_registration_reference="PVARA NOC 2025"),
    lambda c: c.update(check_date=(NOW - timedelta(days=90)).date().isoformat()),
    lambda c: c["api_key_permissions_verified"].update(withdrawals_disabled=False),
    lambda c: c.update(exchange_id="another"),
])
def test_compliance_problems_block(tmp_path: Path, mutate) -> None:  # type: ignore[no-untyped-def]
    root = make_root(tmp_path)
    p = root / "config" / "compliance.json"
    comp = json.loads(p.read_text())
    mutate(comp)
    p.write_text(json.dumps(comp))
    assert not G.preflight(root / "config.live.json", root, ENV, NOW).ok


def test_missing_secrets_block_and_are_not_printed(tmp_path: Path) -> None:
    root = make_root(tmp_path)
    res = G.preflight(root / "config.live.json", root, {}, NOW)
    assert not res.ok
    assert all("x" * 32 not in f for f in res.failures)


@pytest.mark.parametrize("mutate", [
    lambda c: c["exchange"].update(key="abc", secret="def"),
    lambda c: c.update(force_entry_enable=True),
    lambda c: c.update(trading_mode="futures"),
    lambda c: c.update(position_adjustment_enable=True),
    lambda c: c["api_server"].update(listen_ip_address="0.0.0.0"),
    lambda c: c["telegram"].update(enabled=True),
    lambda c: c.update(available_capital=1000),
    lambda c: c["trademind"].update(state_dir="user_data/state/paper"),
])
def test_unsafe_live_config_blocks(tmp_path: Path, mutate) -> None:  # type: ignore[no-untyped-def]
    root = make_root(tmp_path)
    p = root / "config.live.json"
    cfg = json.loads(p.read_text())
    mutate(cfg)
    p.write_text(json.dumps(cfg))
    assert not G.preflight(p, root, ENV, NOW).ok


def test_after_risk_shutdown_live_cannot_start(tmp_path: Path) -> None:
    root = make_root(tmp_path)
    sd = root / "user_data" / "state" / "live"
    store = RiskStateStore(sd / "risk_state.sqlite")
    store.set("halts", {"max_drawdown": {"requires_human": True}}, NOW)
    store.close()
    res = G.preflight(root / "config.live.json", root, ENV, NOW)
    assert not res.ok and any("halts" in f for f in res.failures)


def test_engaged_kill_switch_blocks_live(tmp_path: Path) -> None:
    root = make_root(tmp_path)
    killswitch.engage(root / "user_data" / "state" / "live", "test")
    assert not G.preflight(root / "config.live.json", root, ENV, NOW).ok


class _FakeTTY(io.StringIO):
    def __init__(self, text: str, tty: bool) -> None:
        super().__init__(text)
        self._tty = tty

    def isatty(self) -> bool:
        return self._tty


def test_confirmation_requires_tty_and_exact_phrase(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CI", raising=False)
    phrase = G.confirmation_phrase(50, "USDT")
    assert not G.interactive_confirm(50, "USDT", _FakeTTY(phrase + "\n", tty=False), io.StringIO())
    assert not G.interactive_confirm(50, "USDT", _FakeTTY("yes\n", tty=True), io.StringIO())
    assert G.interactive_confirm(50, "USDT", _FakeTTY(phrase + "\n", tty=True), io.StringIO())
    monkeypatch.setenv("CI", "true")
    assert not G.interactive_confirm(50, "USDT", _FakeTTY(phrase + "\n", tty=True), io.StringIO())


def test_activation_single_use_expiry_and_fingerprint(tmp_path: Path) -> None:
    root = make_root(tmp_path)
    cfg = json.loads((root / "config.live.json").read_text())
    sd = tmp_path / "state"
    ok, msg = G.verify_and_consume_activation(sd, cfg, NOW, root=root)
    assert not ok and "no live activation" in msg  # default: nothing activated
    res = G.preflight(root / "config.live.json", root, ENV, NOW)
    ev = res.evidence
    G.write_activation(sd, ev, "op", NOW)
    changed = {**cfg, "available_capital": 49}
    assert not G.verify_and_consume_activation(sd, changed, NOW + timedelta(minutes=1), root=root)[0]
    assert G.verify_and_consume_activation(sd, cfg, NOW + timedelta(minutes=1), root=root)[0]
    assert not G.verify_and_consume_activation(sd, cfg, NOW + timedelta(minutes=2), root=root)[0]  # consumed
    G.write_activation(sd, ev, "op", NOW)
    assert not G.verify_and_consume_activation(sd, cfg, NOW + timedelta(minutes=30), root=root)[0]  # expired


def test_makefile_default_target_is_not_live() -> None:
    mk = (ROOT / "Makefile").read_text()
    assert ".DEFAULT_GOAL := help" in mk
    compose = (ROOT / "docker-compose.yml").read_text()
    live_block = compose.split("tradebot-live:")[1]
    assert 'profiles: ["live"]' in live_block and 'restart: "no"' in live_block
    paper = json.loads((ROOT / "config.paper.json").read_text())
    assert paper["dry_run"] is True and paper["force_entry_enable"] is False
    assert paper["api_server"]["listen_ip_address"] == "127.0.0.1"
    assert paper["telegram"]["enabled"] is False
    import re

    ports = re.findall(r'^\s*-\s*"([^"]+:\d+:\d+)"\s*$', compose, flags=re.M)
    assert ports and all(p.startswith("127.0.0.1:") for p in ports), ports  # never published publicly


def test_testnet_checker_covers_every_check_the_live_guard_requires() -> None:
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    import testnet_check

    assert {n for n, _ in testnet_check.CHECKS} >= G.REQUIRED_TESTNET_CHECKS



def test_live_requires_clean_testnet_cleanup_and_real_clock(tmp_path: Path) -> None:
    root = make_root(tmp_path)
    tn = root / "reports" / "testnet" / "testnet_check.json"
    good = json.loads(tn.read_text())
    for bad, needle in (({**good, "cleanup": {"status": "unresolved"}}, "cleanup"),
                        ({**good, "cleanup": {"error": "InvalidOrder"}}, "cleanup"),
                        ({**good, "clock_mode": "simulated"}, "real clock")):
        tn.write_text(json.dumps(bad))
        res = G.preflight(root / "config.live.json", root, ENV, NOW)
        assert not res.ok and any(needle in f for f in res.failures)
    tn.write_text(json.dumps({**good, "cleanup": {"status": "dust_only"}}))
    assert not any("testnet" in f for f in G.preflight(root / "config.live.json", root, ENV, NOW).failures)
