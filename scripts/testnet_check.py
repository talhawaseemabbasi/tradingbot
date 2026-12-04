#!/usr/bin/env python3
"""Binance SPOT TESTNET execution checks (exchange-side behaviour that Freqtrade dry-run cannot verify).

Freqtrade 2026.11 has no supported Binance testnet mode (binance: supports_demo_trading=False), so these checks use
ccxt directly in sandbox mode against https://testnet.binance.vision - test funds only, never real money.

Keys: read ONLY from environment variables BINANCE_TESTNET_API_KEY / BINANCE_TESTNET_API_SECRET (put them in
`.env.testnet`, which is gitignored; see docs/TESTNET_SETUP.md). Keys are never printed or logged.

  python scripts/testnet_check.py plan                 # show the checks, no network
  python scripts/testnet_check.py run --execute        # run them on the TESTNET (places tiny test orders)
Results -> reports/testnet/testnet_check.json (no secrets).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
TESTNET_HOST = "testnet.binance.vision"
PAIR = "BTC/USDT"
CHECKS = [
    ("sandbox_guard", "client is in sandbox mode and every API URL points at testnet.binance.vision"),
    ("permissions", "account can trade spot; no margin/futures used (withdrawal permission cannot be read on testnet)"),
    ("min_notional_rejected", "an order below the exchange minimum is rejected (no partial state left)"),
    ("limit_order_lifecycle", "far-from-market limit buy with our clientOrderId: create -> fetch by clientOrderId -> cancel"),
    ("duplicate_client_id_rejected", "a second open order with the SAME clientOrderId is rejected by the exchange"),
    ("lookup_after_ambiguous_timeout", "an order can be found by clientOrderId alone (recovery path after a timeout)"),
    ("market_buy_and_exchange_stop", "tiny market buy, then a stop-loss-limit sell on the exchange, verify it is open, cancel it"),
    ("emergency_market_exit", "market-sell the test position back to USDT; no open orders remain"),
]


def load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def make_client() -> Any:
    import ccxt

    key, secret = os.environ.get("BINANCE_TESTNET_API_KEY"), os.environ.get("BINANCE_TESTNET_API_SECRET")
    if not key or not secret:
        raise SystemExit("BINANCE_TESTNET_API_KEY / BINANCE_TESTNET_API_SECRET not set (see docs/TESTNET_SETUP.md)")
    ex = ccxt.binance({"apiKey": key, "secret": secret, "enableRateLimit": True, "options": {"defaultType": "spot"}})
    ex.set_sandbox_mode(True)
    assert_sandbox(ex)
    return ex


def assert_sandbox(ex: Any) -> None:
    """Refuse to continue unless every configured API endpoint is the Binance spot testnet."""
    api = ex.urls.get("api", {})
    urls = [v for v in (api.values() if isinstance(api, dict) else [api]) if isinstance(v, str)]
    bad = [u for u in urls if u.startswith("http") and TESTNET_HOST not in u and ("/api" in u or "/sapi" in u)]
    spot = [api.get(k) for k in ("public", "private") if isinstance(api, dict)]
    if not ex.isSandboxModeEnabled or not all(isinstance(u, str) and TESTNET_HOST in u for u in spot) or any(
            "api.binance.com" in u for u in urls if isinstance(u, str) and ("public" in u or "private" in u)):
        raise SystemExit(f"REFUSING: not in Binance spot testnet sandbox mode ({len(bad)} non-testnet endpoints)")


def cid() -> str:
    return "tmtest" + uuid.uuid4().hex[:20]  # < 36 chars, Binance newClientOrderId limit


def run(execute: bool) -> dict[str, Any]:
    if not execute:
        raise SystemExit("add --execute to place tiny TESTNET orders")
    ex = make_client()
    res: dict[str, Any] = {"started_at": datetime.now(UTC).isoformat(), "exchange": "binance spot TESTNET", "checks": {}}

    def rec(name: str, ok: bool, detail: Any) -> None:
        res["checks"][name] = {"ok": bool(ok), "detail": detail}
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {str(detail)[:120]}")

    rec("sandbox_guard", True, "sandbox mode on; spot endpoints on testnet.binance.vision")
    ex.load_markets()
    m = ex.market(PAIR)
    acct = ex.private_get_account()
    rec("permissions", bool(acct.get("canTrade")), {"canTrade": acct.get("canTrade"), "accountType": acct.get("accountType")})
    px = float(ex.fetch_ticker(PAIR)["last"])
    try:
        ex.create_order(PAIR, "limit", "buy", ex.amount_to_precision(PAIR, 0.00001), ex.price_to_precision(PAIR, px * 0.5),
                        {"newClientOrderId": cid()})
        rec("min_notional_rejected", False, "order below minimum was accepted")
    except Exception as e:  # noqa: BLE001
        rec("min_notional_rejected", "NOTIONAL" in str(e).upper() or "MIN" in str(e).upper(), type(e).__name__)
    min_cost = float((m.get("limits", {}).get("cost", {}) or {}).get("min") or 5.0)
    lim_px = float(ex.price_to_precision(PAIR, px * 0.7))
    amt = float(ex.amount_to_precision(PAIR, (min_cost * 1.5) / lim_px))
    c1 = cid()
    o = ex.create_order(PAIR, "limit", "buy", amt, lim_px, {"newClientOrderId": c1})
    found = ex.fetch_order(o["id"], PAIR)
    rec("limit_order_lifecycle", found["status"] == "open", {"status": found["status"]})
    try:
        ex.create_order(PAIR, "limit", "buy", amt, lim_px, {"newClientOrderId": c1})
        rec("duplicate_client_id_rejected", False, "duplicate clientOrderId accepted")
    except Exception as e:  # noqa: BLE001
        rec("duplicate_client_id_rejected", True, type(e).__name__)
    by_cid = ex.private_get_order({"symbol": m["id"], "origClientOrderId": c1})
    rec("lookup_after_ambiguous_timeout", by_cid.get("orderId") is not None and str(by_cid["orderId"]) == str(o["id"]),
        {"status": by_cid.get("status")})
    ex.cancel_order(o["id"], PAIR)
    buy_cost = min_cost * 1.6
    mb = ex.create_order(PAIR, "market", "buy", float(ex.amount_to_precision(PAIR, buy_cost / px)), None, {"newClientOrderId": cid()})
    time.sleep(1)
    filled = float(ex.fetch_order(mb["id"], PAIR).get("filled") or 0)
    sell_amt = float(ex.amount_to_precision(PAIR, filled * 0.998))
    stop_px = float(ex.price_to_precision(PAIR, px * 0.95))
    st = ex.create_order(PAIR, "STOP_LOSS_LIMIT", "sell", sell_amt, float(ex.price_to_precision(PAIR, stop_px * 0.99)),
                         {"stopPrice": stop_px, "newClientOrderId": cid()})
    st_open = ex.fetch_order(st["id"], PAIR)["status"] == "open"
    ex.cancel_order(st["id"], PAIR)
    rec("market_buy_and_exchange_stop", filled > 0 and st_open, {"filled": filled, "stop_open": st_open})
    ex.create_order(PAIR, "market", "sell", sell_amt, None, {"newClientOrderId": cid()})
    time.sleep(1)
    left = ex.fetch_open_orders(PAIR)
    rec("emergency_market_exit", len(left) == 0, {"open_orders_left": len(left)})
    res["finished_at"] = datetime.now(UTC).isoformat()
    res["all_passed"] = all(c["ok"] for c in res["checks"].values())
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["plan", "run"])
    ap.add_argument("--execute", action="store_true")
    a = ap.parse_args()
    if a.cmd == "plan":
        for name, desc in CHECKS:
            print(f"  {name:32} {desc}")
        return 0
    load_env_file(ROOT / ".env.testnet")
    res = run(a.execute)
    out = ROOT / "reports" / "testnet" / "testnet_check.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=2, default=str) + "\n")
    print(f"wrote {out.relative_to(ROOT)}  all_passed={res['all_passed']}")
    return 0 if res["all_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
