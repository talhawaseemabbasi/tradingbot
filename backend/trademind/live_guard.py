"""Live-activation guard: evidence checks, interactive confirmation, single-use activation.

Live trading requires ALL of the following, checked locally by the operator via ``make live``:
  1. A separate live config (dry_run=false) that is spot-only, no leverage, force-entry disabled,
     API bound to localhost, Freqtrade Telegram disabled, keys NOT in the file.
  2. A live risk config with an operator-selected capital cap and loss tolerance.
  3. A gate report with overall PASS for the same strategy fingerprint.
  4. Paper-trading evidence covering at least the preregistered minimum number of days.
  5. A compliance record verified by the operator within ``max_age_days``.
  6. Exchange credentials present in the environment (never printed).
  7. No engaged kill switch and no unresolved halts in the live state directory.
  8. An interactive typed confirmation on a TTY.
Only then is a short-lived activation record written. The strategy (running live) verifies and
consumes it at start-up; a restart needs a new activation. Nothing here can be triggered from the
dashboard, Telegram or CI.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from trademind.risk import killswitch
from trademind.risk.config import load_risk_config

ACTIVATION_FILE = "ACTIVATION.json"
ACTIVATION_TTL_MINUTES = 15
REQUIRED_SECRET_ENV = ("FREQTRADE__EXCHANGE__KEY", "FREQTRADE__EXCHANGE__SECRET")
REQUIRED_API_ENV = ("FREQTRADE__API_SERVER__USERNAME", "FREQTRADE__API_SERVER__PASSWORD",
                    "FREQTRADE__API_SERVER__JWT_SECRET_KEY")


@dataclass
class PreflightResult:
    ok: bool
    failures: list[str] = field(default_factory=list)
    evidence: dict[str, Any] = field(default_factory=dict)


REQUIRED_TESTNET_CHECKS = frozenset({
    "sandbox_guard", "permissions", "min_notional_rejected", "limit_order_lifecycle", "duplicate_client_id_rejected",
    "lookup_after_ambiguous_timeout", "market_buy_and_exchange_stop", "emergency_market_exit",
    "journal_client_id_roundtrip", "journal_resolves_never_placed_order", "journal_cancels_orphan_open_order",
})


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def live_fingerprint(config: Mapping[str, Any]) -> str:
    """Hash of the safety-relevant parts of the running config (same in CLI and strategy)."""
    tm = config.get("trademind", {})
    relevant = {
        "dry_run": config.get("dry_run"),
        "exchange": (config.get("exchange") or {}).get("name"),
        "pairs": sorted((config.get("exchange") or {}).get("pair_whitelist", [])),
        "stake_currency": config.get("stake_currency"),
        "available_capital": config.get("available_capital"),
        "max_open_trades": config.get("max_open_trades"),
        "trading_mode": config.get("trading_mode"),
        "strategy": tm.get("strategy"),
        "model": tm.get("model"),
        "freqai_identifier": (config.get("freqai") or {}).get("identifier"),
    }
    return hashlib.sha256(json.dumps(relevant, sort_keys=True, default=str).encode()).hexdigest()


def _check_config(cfg: Mapping[str, Any], failures: list[str]) -> None:
    if cfg.get("dry_run") is not False:
        failures.append("live config must set dry_run=false (refusing ambiguous config)")
    if cfg.get("trading_mode", "spot") != "spot":
        failures.append("trading_mode must be spot")
    if cfg.get("margin_mode") not in (None, ""):
        failures.append("margin_mode must be empty (no margin/leverage)")
    if cfg.get("force_entry_enable"):
        failures.append("force_entry_enable must be false")
    if cfg.get("position_adjustment_enable"):
        failures.append("position_adjustment_enable must be false (no averaging down)")
    ex = cfg.get("exchange") or {}
    if not ex.get("name") or "REPLACE" in str(ex.get("name")):
        failures.append("exchange name not set to a verified exchange")
    if ex.get("key") or ex.get("secret") or ex.get("password"):
        failures.append("exchange credentials must not be stored in the config file (use .env.live)")
    api = cfg.get("api_server") or {}
    if api.get("enabled") and api.get("listen_ip_address") not in ("127.0.0.1", "localhost", "::1"):
        failures.append("api_server must listen on localhost only")
    if api.get("password") or api.get("jwt_secret_key"):
        failures.append("api_server credentials must not be stored in the config file")
    if (cfg.get("telegram") or {}).get("enabled"):
        failures.append("Freqtrade interactive Telegram must stay disabled (use read-only notifier)")
    if not cfg.get("available_capital") or float(cfg.get("available_capital", 0)) <= 0:
        failures.append("available_capital (operator capital cap) must be set > 0")
    tm = cfg.get("trademind") or {}
    if tm.get("mode") != "live":
        failures.append("trademind.mode must be 'live' in the live config")
    if "live" not in str(tm.get("state_dir", "")) or "live" not in str(cfg.get("db_url", "")):
        failures.append("live state_dir and db_url must be separate from paper (contain 'live')")
    if "live" not in str((cfg.get("freqai") or {}).get("identifier", "")):
        failures.append("freqai.identifier must be live-specific")


def check_compliance(path: Path, now: datetime, failures: list[str]) -> dict[str, Any] | None:
    if not path.exists():
        failures.append(f"compliance record missing: {path}")
        return None
    rec = json.loads(path.read_text())
    required_text = ["exchange_id", "legal_entity", "regulator", "license_or_registration_reference",
                     "license_status_source_url", "license_status_as_verified", "operator_name", "check_date"]
    for k in required_text:
        if not str(rec.get(k, "")).strip():
            failures.append(f"compliance.{k} is empty")
    for k in ("service_available_to_operator_residence", "spot_api_trading_permitted",
              "tax_and_reporting_obligations_reviewed_by_owner", "verified_by_operator"):
        if rec.get(k) is not True:
            failures.append(f"compliance.{k} must be true")
    for group in ("api_key_permissions_verified", "supported_order_types_verified"):
        for k, v in (rec.get(group) or {}).items():
            if v is not True:
                failures.append(f"compliance.{group}.{k} must be true")
        if not rec.get(group):
            failures.append(f"compliance.{group} missing")
    if "noc" in str(rec.get("license_or_registration_reference", "")).lower():
        failures.append("an NOC is not a license; record the actual license/registration reference")
    try:
        checked = datetime.fromisoformat(str(rec.get("check_date"))).replace(tzinfo=UTC)
        if now - checked > timedelta(days=int(rec.get("max_age_days", 30))):
            failures.append("compliance check is older than max_age_days; re-verify")
    except ValueError:
        failures.append("compliance.check_date must be ISO date (YYYY-MM-DD)")
    return rec


def preflight(
    config_path: Path, root: Path, env: Mapping[str, str], now: datetime | None = None,
) -> PreflightResult:
    now = now or datetime.now(UTC)
    failures: list[str] = []
    evidence: dict[str, Any] = {}

    if not config_path.exists():
        return PreflightResult(False, [f"live config not found: {config_path} (copy config.live.example.json)"])
    cfg = json.loads(config_path.read_text())
    _check_config(cfg, failures)
    tm = cfg.get("trademind") or {}

    # Risk config with capital cap.
    risk_path = root / tm.get("risk_config", "config/risk.live.json")
    try:
        risk = load_risk_config(risk_path)
        if risk.mode != "live":
            failures.append("risk config mode must be 'live'")
        if risk.live_max_capital is not None and cfg.get("available_capital"):
            if float(cfg["available_capital"]) > risk.live_max_capital:
                failures.append("available_capital exceeds risk.live_max_capital")
        evidence["live_max_capital"] = risk.live_max_capital
        evidence["live_max_loss_tolerance"] = risk.live_max_loss_tolerance
    except FileNotFoundError:
        failures.append(f"live risk config missing: {risk_path}")
    except Exception as exc:  # validation errors
        failures.append(f"live risk config invalid: {exc}")

    # Validation gate (V2): every live requirement PASS, tied to the current code fingerprint.
    gate_path = root / tm.get("gate_report", "reports/VALIDATION_GATE.json")
    code_fp = code_fingerprint(root)
    if not gate_path.exists():
        failures.append(f"validation gate missing: {gate_path} (run make report)")
    else:
        gate = json.loads(gate_path.read_text())
        verdict = (gate.get("verdicts") or {}).get("real_money_readiness")
        if verdict != "PASS":
            failures.append(f"validation gate real_money_readiness={verdict} (must be PASS)")
        reqs = gate.get("requirements") or []
        if not reqs:
            failures.append("validation gate lists no live requirements")
        for r in reqs:
            if r.get("status") != "PASS":
                failures.append(f"live requirement {r.get('id')} '{r.get('name')}' is {r.get('status')}")
        if gate.get("code_fingerprint") != code_fp:
            failures.append("validation gate was produced for different code (re-run validation)")
        evidence["gate_sha256"] = _sha256_file(gate_path)
    review = root / "reports" / "INDEPENDENT_REVIEW.json"
    if not review.exists():
        failures.append("independent review record missing (reports/INDEPENDENT_REVIEW.json)")
    else:
        rv = json.loads(review.read_text())
        if rv.get("verdict") != "approved" or not rv.get("reviewer") or rv.get("code_fingerprint") != code_fp:
            failures.append("independent review must be 'approved', name the reviewer and match the current code")
    evidence["code_fingerprint"] = code_fp
    registry = root / "config" / "approved_strategies.json"
    evidence["registry_sha256"] = _sha256_file(registry) if registry.exists() else None
    if risk_path.exists():
        evidence["risk_sha256"] = _sha256_file(risk_path)

    # Paper evidence.
    paper_path = root / "reports" / "paper_evidence.json"
    research = json.loads((root / "config" / "research.json").read_text())
    min_days = research.get("paper", {}).get("min_days", 60)
    if not paper_path.exists():
        failures.append("paper evidence missing: reports/paper_evidence.json (run make paper-report)")
    else:
        pe = json.loads(paper_path.read_text())
        if (pe.get("continuous_days") or 0) < min_days:
            failures.append(f"paper evidence covers {pe.get('continuous_days')} days < {min_days}")
        if pe.get("unresolved_incidents"):
            failures.append("paper evidence lists unresolved incidents")

    compliance = check_compliance(root / tm.get("compliance_record", "config/compliance.json"), now, failures)
    if compliance:
        if compliance.get("exchange_id") != (cfg.get("exchange") or {}).get("name"):
            failures.append("compliance.exchange_id does not match live config exchange")

    # V4: exchange-side execution evidence. A testnet run with every check passing, including the order-journal
    # reconciliation checks, is required before any live start (it never substitutes for the other requirements).
    tn_path = root / "reports" / "testnet" / "testnet_check.json"
    if not tn_path.exists():
        failures.append("testnet execution checks not run (make testnet-check; docs/TESTNET_SETUP.md)")
    else:
        tn = json.loads(tn_path.read_text())
        passed = {k for k, v in (tn.get("checks") or {}).items() if v.get("ok")}
        missing = sorted(REQUIRED_TESTNET_CHECKS - passed)
        if not tn.get("all_passed") or not tn.get("completed") or missing:
            failures.append(f"testnet checks incomplete or failing (missing/failed: {', '.join(missing) or 'see report'})")
        if (tn.get("cleanup") or {}).get("status") not in ("clean", "dust_only"):
            failures.append("testnet cleanup did not finish cleanly (test-generated orders/exposure may remain)")
        if tn.get("clock_mode") != "real":
            failures.append("testnet reconciliation check must run on the real clock (not --simulated-clock)")
        evidence["testnet_sha256"] = _sha256_file(tn_path)

    for k in REQUIRED_SECRET_ENV + REQUIRED_API_ENV:
        if not env.get(k):
            failures.append(f"environment variable {k} not set (value never printed)")

    state_dir = root / tm.get("state_dir", "user_data/state/live")
    if killswitch.is_engaged(state_dir):
        failures.append("live kill switch is engaged; review and disengage first")
    halts = _read_halts(state_dir)
    if halts:
        failures.append(f"live state has unresolved halts requiring review: {sorted(halts)}")

    evidence["config_fingerprint"] = live_fingerprint(cfg)
    evidence["config_sha256"] = _sha256_file(config_path)
    return PreflightResult(not failures, failures, evidence)


def code_fingerprint(root: Path) -> str:
    """SHA-256 over every Python source that can influence trading decisions."""
    h = hashlib.sha256()
    for d in ("backend/trademind", "user_data/strategies", "user_data/freqaimodels"):
        for f in sorted((root / d).rglob("*.py")) if (root / d).exists() else []:
            h.update(str(f.relative_to(root)).encode())
            h.update(f.read_bytes())
    return h.hexdigest()


def _strategy_fp(cfg: Mapping[str, Any]) -> str:
    tm = cfg.get("trademind") or {}
    fq = cfg.get("freqai") or {}
    relevant = {"strategy": tm.get("strategy"), "model": tm.get("model"),
                "features": fq.get("feature_parameters"), "params": fq.get("model_training_parameters"),
                "train_period_days": fq.get("train_period_days")}
    return hashlib.sha256(json.dumps(relevant, sort_keys=True).encode()).hexdigest()[:16]


strategy_fingerprint = _strategy_fp


def _read_halts(state_dir: Path) -> dict[str, Any]:
    db = state_dir / "risk_state.sqlite"
    if not db.exists():
        return {}
    from trademind.risk.state import RiskStateStore

    store = RiskStateStore(db, read_only=True)
    try:
        return store.get("halts", {}) or {}
    finally:
        store.close()


def confirmation_phrase(capital: float, currency: str) -> str:
    return f"I ACCEPT REAL-MONEY RISK UP TO {capital:g} {currency}"


def interactive_confirm(capital: float, currency: str, stdin: Any = None, stdout: Any = None) -> bool:
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    if not stdin.isatty():
        stdout.write("Refusing: live activation requires an interactive terminal (TTY).\n")
        return False
    if os.environ.get("CI"):
        stdout.write("Refusing: live activation is disabled in CI.\n")
        return False
    phrase = confirmation_phrase(capital, currency)
    stdout.write(
        "\nLIVE TRADING USES REAL MONEY. The strategy is unproven and can lose money.\n"
        "Stops can gap or fail. You are responsible for legal, tax and exchange compliance.\n"
        f"Type exactly:\n  {phrase}\n> "
    )
    stdout.flush()
    return stdin.readline().strip() == phrase


def write_activation(state_dir: Path, evidence: dict[str, Any], operator: str, now: datetime | None = None) -> Path:
    now = now or datetime.now(UTC)
    state_dir.mkdir(parents=True, exist_ok=True)
    rec = {
        "created_at": now.isoformat(),
        "expires_at": (now + timedelta(minutes=ACTIVATION_TTL_MINUTES)).isoformat(),
        "operator": operator,
        "config_fingerprint": evidence["config_fingerprint"],
        "evidence": evidence,
        "consumed_at": None,
    }
    path = state_dir / ACTIVATION_FILE
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(rec, indent=2))
    os.replace(tmp, path)
    return path


def verify_and_consume_activation(
    state_dir: Path, config: Mapping[str, Any], now: datetime | None = None, root: Path | None = None,
) -> tuple[bool, str]:
    """Called by the strategy at live start-up. Single use; fails closed on any problem. The activation is tied
    to the code, risk config, strategy registry and validation gate that were checked by the preflight."""
    now = now or datetime.now(UTC)
    root = root or Path.cwd()
    path = state_dir / ACTIVATION_FILE
    if not path.exists():
        return False, "no live activation record (run `make live` interactively)"
    try:
        rec = json.loads(path.read_text())
    except Exception:
        return False, "activation record unreadable"
    if rec.get("consumed_at"):
        return False, "activation already consumed by a previous start; re-run `make live`"
    try:
        expires = datetime.fromisoformat(rec["expires_at"])
    except Exception:
        return False, "activation record malformed"
    if now > expires:
        return False, "activation expired; re-run `make live`"
    if rec.get("config_fingerprint") != live_fingerprint(config):
        return False, "running config differs from the config approved at activation"
    ev = rec.get("evidence") or {}
    if ev.get("code_fingerprint") != code_fingerprint(root):
        return False, "code changed since activation (stale approval)"
    tm = config.get("trademind") or {}
    checks = {"risk_sha256": root / tm.get("risk_config", "config/risk.live.json"),
              "registry_sha256": root / "config" / "approved_strategies.json",
              "gate_sha256": root / tm.get("gate_report", "reports/VALIDATION_GATE.json")}
    for key, path in checks.items():
        cur = _sha256_file(path) if path.exists() else None
        if ev.get(key) != cur:
            return False, f"{path.name} changed since activation (stale approval)"
    rec["consumed_at"] = now.isoformat()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(rec, indent=2))
    os.replace(tmp, path)
    return True, "activation verified and consumed"
