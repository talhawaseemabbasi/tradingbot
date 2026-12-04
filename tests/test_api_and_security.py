from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from trademind.api.app import ApiSettings, create_app
from trademind.notify import Notifier
from trademind.redact import REDACTED, RedactingFilter, redact_obj, redact_text
from trademind.risk import killswitch
from trademind.risk.state import RiskStateStore

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "t" * 40
NOW = datetime(2026, 12, 4, 12, tzinfo=UTC)


@pytest.fixture
def settings(tmp_path: Path) -> ApiSettings:
    sd = tmp_path / "state"
    store = RiskStateStore(sd / "risk_state.sqlite")
    store.set("heartbeat", {"ts": NOW.isoformat(), "open_trades": 0}, NOW)
    store.set("hwm", 101.0, NOW)
    store.log_event(NOW, "warning", "cooldown", "3 consecutive losses")
    store.log_decision(NOW, "BTC/USDT", "evaluate", False, ["no_strategy_signal"], {"x": 1})
    store.record_signal("BTC/USDT", NOW, 0.001, 0.004, 1, False, None, {}, NOW)
    store.record_equity(NOW, 100.0, 0.0, 0.0, 0.0, 101.0, 0.0099)
    store.close()
    logs = tmp_path / "freqtrade.log"
    logs.write_text("line one\napi_key=supersecretvalue123\n")
    return ApiSettings(mode="paper", state_dir=sd, models_dir=tmp_path / "models", log_file=logs,
                       risk_config_path=ROOT / "config" / "risk.example.json", api_token=TOKEN,
                       freqtrade_url="http://127.0.0.1:9", static_dir=None)


def client(settings: ApiSettings) -> TestClient:
    return TestClient(create_app(settings))


def auth() -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKEN}"}


def test_short_or_missing_token_refuses_to_start(settings: ApiSettings) -> None:
    settings.api_token = "short"
    with pytest.raises(RuntimeError):
        create_app(settings)


def test_health_is_public_but_minimal(settings: ApiSettings) -> None:
    r = client(settings).get("/api/health")
    assert r.status_code == 200 and r.json() == {"status": "ok", "mode": "paper"}


@pytest.mark.parametrize("path", ["/api/overview", "/api/risk", "/api/signals", "/api/decisions", "/api/events",
                                  "/api/equity", "/api/model", "/api/logs", "/api/health/detail", "/api/trades"])
def test_endpoints_require_valid_token(settings: ApiSettings, path: str) -> None:
    c = client(settings)
    assert c.get(path).status_code == 401
    assert c.get(path, headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert c.get(path, headers={"Authorization": TOKEN}).status_code == 401


def test_authenticated_reads(settings: ApiSettings) -> None:
    c = client(settings)
    assert c.get("/api/risk", headers=auth()).json()["hwm"] == 101.0
    assert c.get("/api/events", headers=auth()).json()["items"][0]["kind"] == "cooldown"
    d = c.get("/api/decisions", headers=auth()).json()["items"][0]
    assert d["approved"] is False and d["reasons"] == ["no_strategy_signal"]
    assert c.get("/api/signals", headers=auth()).json()["items"][0]["signal"] is False
    assert len(c.get("/api/equity", headers=auth()).json()["items"]) == 1
    logs = c.get("/api/logs", headers=auth()).json()["items"]
    assert "supersecretvalue123" not in " ".join(logs) and REDACTED in " ".join(logs)


def test_freqtrade_unreachable_reports_null_not_fake(settings: ApiSettings) -> None:
    o = client(settings).get("/api/overview", headers=auth()).json()
    assert o["equity"] is None and o["realized_pnl"] is None and o["errors"]
    assert o["sources"]["freqtrade_api"] is False
    assert client(settings).get("/api/trades", headers=auth()).status_code == 503


def test_kill_switch_visible(settings: ApiSettings) -> None:
    killswitch.engage(settings.state_dir, "drill")
    assert client(settings).get("/api/risk", headers=auth()).json()["kill_switch"]["reason"] == "drill"


@pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
def test_api_has_no_write_endpoints(settings: ApiSettings, method: str) -> None:
    c = client(settings)
    for path in ("/api/risk", "/api/overview", "/api/trades", "/api/killswitch", "/api/forceenter"):
        assert getattr(c, method)(path, headers=auth()).status_code in (404, 405)


def test_api_binds_localhost_by_default() -> None:
    src = (ROOT / "backend" / "trademind" / "api" / "__main__.py").read_text()
    assert '"TRADEMIND_API_HOST", "127.0.0.1"' in src


# ---------------------------------------------------------------- redaction
def test_redact_env_and_patterns(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FREQTRADE__EXCHANGE__SECRET", "abcdefghijklmnop1234")
    s = redact_text("secret is abcdefghijklmnop1234; Bearer xyz.abc; password=hunter22 123456789:" + "A" * 35)
    assert "abcdefghijklmnop1234" not in s and "hunter22" not in s and "xyz.abc" not in s and "A" * 35 not in s


def test_redact_obj_keys() -> None:
    out = redact_obj({"exchange": {"key": "k123", "secret": "s456", "name": "binance"}, "api_server": {"password": "p"}})
    assert out["exchange"]["key"] == REDACTED and out["exchange"]["secret"] == REDACTED
    assert out["exchange"]["name"] == "binance" and out["api_server"]["password"] == REDACTED


def test_logging_filter_scrubs(caplog: pytest.LogCaptureFixture) -> None:
    logger = logging.getLogger("tm.test")
    handler = logging.StreamHandler()
    handler.addFilter(RedactingFilter())
    logger.addHandler(handler)
    rec = logging.LogRecord("tm.test", logging.INFO, __file__, 1, "token=%s", ("abc123secret",), None)
    handler.filter(rec)
    assert "abc123secret" not in rec.getMessage()


# ---------------------------------------------------------------- notifier
def test_notifier_disabled_without_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TRADEMIND_TELEGRAM_BOT_TOKEN", raising=False)
    n = Notifier("paper", token=None, chat_id=None)
    assert not n.enabled
    n.send("x", "y")  # no-op, no network


def test_notifier_is_send_only_and_redacts() -> None:
    sent: list[dict] = []

    class R:
        status_code = 200

    def fake_post(url: str, json: dict, timeout: float) -> R:  # noqa: A002
        sent.append({"url": url, **json})
        return R()

    with patch("trademind.notify.requests.post", side_effect=fake_post):
        n = Notifier("paper", token="123456789:" + "B" * 35, chat_id="42", min_interval_s=0)
        n.send("risk", "password=topsecret1 tripped")
        import time

        for _ in range(50):
            if sent:
                break
            time.sleep(0.02)
    assert sent and sent[0]["url"].endswith("/sendMessage")
    assert "topsecret1" not in sent[0]["text"] and sent[0]["text"].startswith("[PAPER - SIMULATED, no real money]")
    src = (ROOT / "backend" / "trademind" / "notify.py").read_text()
    assert "getUpdates" not in src  # never polls for commands


def test_no_secrets_committed_in_configs() -> None:
    for name in ("config.paper.json", "config.live.example.json"):
        cfg = json.loads((ROOT / name).read_text())
        assert cfg["exchange"]["key"] == "" and cfg["exchange"]["secret"] == ""
        assert cfg["api_server"]["password"] == "" and cfg["api_server"]["jwt_secret_key"] == ""
    assert ".env" in (ROOT / ".gitignore").read_text()


V2_PATHS = ["/api/v2/performance", "/api/v2/scanner", "/api/v2/positions", "/api/v2/risk", "/api/v2/models",
            "/api/v2/system", "/api/v2/deployment", "/api/v2/reports"]


@pytest.mark.parametrize("path", V2_PATHS)
def test_v2_endpoints_require_token_and_never_invent_numbers(settings: ApiSettings, path: str) -> None:
    c = client(settings)
    assert c.get(path).status_code == 401
    r = c.get(path, headers=auth())
    assert r.status_code == 200
    body = r.json()
    assert body["mode"] == "paper"
    if "evidence" in body:
        assert body["evidence"] in ("paper", "backtest+paper")
    if path == "/api/v2/performance":
        assert body["overall"]["trades"] == 0 and body["errors"]  # Freqtrade unreachable -> empty, flagged
    if path == "/api/v2/risk":
        assert body["exposure"] is None or isinstance(body["exposure"], float)
    for m in ("post", "put", "delete"):
        assert getattr(c, m)(path, headers=auth()).status_code in (404, 405)


def test_rate_limit_returns_429(settings: ApiSettings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TRADEMIND_API_RATE_PER_MIN", "5")
    c = client(settings)
    codes = [c.get("/api/health").status_code for _ in range(8)]
    assert codes[:5] == [200] * 5 and 429 in codes[5:]


def test_secret_scanner_detects_and_ignores_correctly(tmp_path: Path) -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location("security_check", ROOT / "scripts" / "security_check.py")
    sc = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(sc)
    bad = tmp_path / "bad.env"
    bad.write_text("API_KEY=Zx81kQpLm2Vb7Nc4Hd9Rt6Yw3Ue5Ia0So1\nTOKEN=\nNEXT=1\n")
    ok = tmp_path / "ok.env"
    ok.write_text("PASSWORD=change-me-generated-by-make-setup\nTOKEN=\nAPI_KEY=\n")
    pem = tmp_path / "k.txt"
    pem.write_text("-----BEGIN PRIVATE KEY-----\nabc\n")
    import trademind  # noqa: F401
    sc.ROOT = tmp_path
    hits = sc.secret_scan([bad, ok, pem])
    files = {h["file"] for h in hits}
    assert files == {"bad.env", "k.txt"}
    assert all("Zx81kQpLm2Vb7Nc4" not in h["match"] for h in hits)  # findings never echo the full secret
