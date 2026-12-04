#!/usr/bin/env python3
"""Binance SPOT TESTNET execution checks (exchange-side behaviour that Freqtrade dry-run cannot verify).

Freqtrade 2026.11 has no supported Binance testnet mode (binance: supports_demo_trading=False), so these checks use
ccxt directly in sandbox mode against https://testnet.binance.vision - test funds only, never real money.

Keys: read ONLY from environment variables BINANCE_TESTNET_API_KEY / BINANCE_TESTNET_API_SECRET (put them in
`.env.testnet`, which is gitignored; see docs/TESTNET_SETUP.md). Keys are never printed or logged.

  python scripts/testnet_check.py plan                 # show the checks, no network
  python scripts/testnet_check.py public               # no keys, no orders: sandbox endpoints selected + reachable
  python scripts/testnet_check.py run --execute        # run them on the TESTNET (places tiny test orders)
Results -> reports/testnet/testnet_check.json / testnet_public.json (no secrets). Every check is isolated; cleanup
(cancel open test orders, sell back test BTC bought during the run) always runs; results are always written.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
import uuid
from datetime import UTC, datetime, timedelta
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
    ("journal_client_id_roundtrip", "TradeMind order journal assigns+records the client id; exchange echoes the same id"),
    ("journal_resolves_never_placed_order", "order that never reached Binance -> NOT_PLACED only after >= 3 lookups over 5 min + history check"),
    ("journal_cancels_orphan_open_order", "order accepted but response 'lost' -> found by client id, cancelled automatically"),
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


def public_check() -> dict[str, Any]:
    """No keys, no orders: prove that sandbox mode selects the testnet endpoints and that they answer."""
    import ccxt

    ex = ccxt.binance({"enableRateLimit": True, "options": {"defaultType": "spot"}})
    ex.set_sandbox_mode(True)
    assert_sandbox(ex)
    t = ex.public_get_time()
    m = ex.load_markets()
    skew = (int(t["serverTime"]) - int(time.time() * 1000)) / 1000
    return {"sandbox_endpoints": {k: v for k, v in ex.urls["api"].items() if k in ("public", "private")},
            "server_time_skew_s": round(skew, 2), "btc_usdt_listed": PAIR in m}


def run(execute: bool) -> dict[str, Any]:
    if not execute:
        raise SystemExit("add --execute to place tiny TESTNET orders")
    sys.path.insert(0, str(ROOT / "backend"))
    from trademind.ft import order_journal as OJ

    ex = make_client()
    res: dict[str, Any] = {"started_at": datetime.now(UTC).isoformat(), "exchange": "binance spot TESTNET",
                           "scope": "exchange API behaviour + TradeMind order-journal reconciliation against the real API "
                                    "semantics, via ccxt. NOT the Freqtrade production order loop (see docs/TESTNET_SETUP.md).",
                           "checks": {}, "completed": False}

    def rec(name: str, ok: bool, detail: Any) -> None:
        res["checks"][name] = {"ok": bool(ok), "detail": detail}
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {str(detail)[:120]}")

    def attempt(name: str, fn: Any) -> Any:
        try:
            return fn()
        except Exception as e:  # noqa: BLE001 - record and continue; cleanup runs in `finally`
            rec(name, False, f"{type(e).__name__}: {str(e)[:150]}")
            return None

    rec("sandbox_guard", True, "sandbox mode on; spot endpoints on testnet.binance.vision")
    m: dict[str, Any] = {}
    base = PAIR.split("/")[0]
    start_base = 0.0
    try:
        ex.load_markets()
        m = ex.market(PAIR)
        start_base = float(ex.fetch_balance().get(base, {}).get("total") or 0.0)
        acct = ex.private_get_account()
        rec("permissions", bool(acct.get("canTrade")), {"canTrade": acct.get("canTrade"), "accountType": acct.get("accountType")})
        px = float(ex.fetch_ticker(PAIR)["last"])
        min_cost = float((m.get("limits", {}).get("cost", {}) or {}).get("min") or 5.0)
        lim_px = float(ex.price_to_precision(PAIR, px * 0.7))
        amt = float(ex.amount_to_precision(PAIR, (min_cost * 1.5) / lim_px))

        def min_notional() -> None:
            try:
                ex.create_order(PAIR, "limit", "buy", ex.amount_to_precision(PAIR, 0.00001), ex.price_to_precision(PAIR, px * 0.5),
                                {"newClientOrderId": cid()})
                rec("min_notional_rejected", False, "order below minimum was accepted")
            except Exception as e:  # noqa: BLE001
                rec("min_notional_rejected", "NOTIONAL" in str(e).upper() or "MIN" in str(e).upper(), type(e).__name__)
        attempt("min_notional_rejected", min_notional)

        def lifecycle() -> None:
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
            rec("lookup_after_ambiguous_timeout", str(by_cid.get("orderId")) == str(o["id"]), {"status": by_cid.get("status")})
            ex.cancel_order(o["id"], PAIR)
        attempt("limit_order_lifecycle", lifecycle)

        # --- TradeMind order journal against the real API semantics (the code that runs in live mode) ---
        tmp = Path(tempfile.mkdtemp(prefix="tm-testnet-journal-"))
        j = OJ.OrderJournal(tmp / "order_journal.sqlite", prefix="tmtn")
        raw_create = ex.create_order  # unwrapped, to simulate an order whose response was lost

        def journal_roundtrip() -> None:
            OJ.install(ex, j)
            o = ex.create_order(PAIR, "limit", "buy", amt, lim_px)  # journal assigns and records the client id
            row = next(r for r in j.rows() if r["exchange_order_id"] == str(o["id"]))
            ok = row["state"] == OJ.ACKNOWLEDGED and o.get("clientOrderId") == row["coid"]
            ex.cancel_order(o["id"], PAIR)
            rec("journal_client_id_roundtrip", ok, {"journal_state": row["state"], "client_id_matches": o.get("clientOrderId") == row["coid"]})
        attempt("journal_client_id_roundtrip", journal_roundtrip)

        def journal_not_placed() -> None:
            now = datetime.now(UTC)
            coid = j.new_coid()
            j.begin(coid, PAIR, "buy", "market", amt, None, "entry", now)  # journaled, request "lost" before the exchange
            j.set_state(coid, OJ.AMBIGUOUS, now)
            time.sleep(12)  # Binance receive window (10 s) has passed
            ev = []
            for sec in (61, 122, 183, 365):  # V5 rule: >= 3 not-found lookups over >= 5 min + real order-history check
                ev += OJ.reconcile(ex, j, set(), now + timedelta(seconds=sec), settle_s=60)
            rec("journal_resolves_never_placed_order", j.get(coid)["state"] == OJ.NOT_PLACED,
                {"state": j.get(coid)["state"], "events": [e["kind"] for e in ev]})
        attempt("journal_resolves_never_placed_order", journal_not_placed)

        def journal_orphan_open() -> None:
            now = datetime.now(UTC)
            coid = j.new_coid()
            j.begin(coid, PAIR, "buy", "limit", amt, lim_px, "entry", now)
            raw_create(PAIR, "limit", "buy", amt, lim_px, {"newClientOrderId": coid})  # accepted, response "lost"
            j.set_state(coid, OJ.AMBIGUOUS, now)
            ev = OJ.reconcile(ex, j, set(), now + timedelta(seconds=61), settle_s=60)
            st = ex.private_get_order({"symbol": m["id"], "origClientOrderId": coid}).get("status")
            rec("journal_cancels_orphan_open_order", j.get(coid)["state"] == OJ.ORPHAN_CANCELLED and st == "CANCELED",
                {"journal_state": j.get(coid)["state"], "exchange_status": st, "events": [e["kind"] for e in ev]})
        attempt("journal_cancels_orphan_open_order", journal_orphan_open)
        ex.create_order = raw_create  # back to the plain client for the remaining checks

        def stop_and_exit() -> None:
            buy_cost = min_cost * 1.6
            mb = ex.create_order(PAIR, "market", "buy", float(ex.amount_to_precision(PAIR, buy_cost / px)), None,
                                 {"newClientOrderId": cid()})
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
        attempt("market_buy_and_exchange_stop", stop_and_exit)
        res["completed"] = True
    except Exception as e:  # noqa: BLE001
        rec("run_aborted", False, f"{type(e).__name__}: {str(e)[:150]}")
    finally:  # leave the testnet account clean even after a failure
        cleanup: dict[str, Any] = {}
        try:
            for o in ex.fetch_open_orders(PAIR):
                ex.cancel_order(o["id"], PAIR)
                cleanup.setdefault("cancelled", []).append(o["id"])
            extra = float(ex.fetch_balance().get(base, {}).get("total") or 0.0) - start_base
            if m and extra > 0:
                q = float(ex.amount_to_precision(PAIR, extra * 0.999))
                if q * float(ex.fetch_ticker(PAIR)["last"]) > float((m.get("limits", {}).get("cost", {}) or {}).get("min") or 5.0):
                    ex.create_order(PAIR, "market", "sell", q, None, {"newClientOrderId": cid()})
                    cleanup["sold_back"] = q
        except Exception as e:  # noqa: BLE001
            cleanup["error"] = f"{type(e).__name__}: cleanup incomplete - check the testnet account"
        res["cleanup"] = cleanup
    res["finished_at"] = datetime.now(UTC).isoformat()
    res["all_passed"] = res["completed"] and all(c["ok"] for c in res["checks"].values())
    return res


def write(res: dict[str, Any], name: str) -> Path:
    out = ROOT / "reports" / "testnet" / name
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=2, default=str) + "\n")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["plan", "public", "run"])
    ap.add_argument("--execute", action="store_true")
    a = ap.parse_args()
    if a.cmd == "plan":
        for name, desc in CHECKS:
            print(f"  {name:36} {desc}")
        return 0
    if a.cmd == "public":
        r = {"at": datetime.now(UTC).isoformat(), **public_check()}
        print(json.dumps(r, indent=2))
        print(f"wrote {write(r, 'testnet_public.json').relative_to(ROOT)} (no keys used, no orders placed)")
        return 0
    load_env_file(ROOT / ".env.testnet")
    res = run(a.execute)
    print(f"wrote {write(res, 'testnet_check.json').relative_to(ROOT)}  all_passed={res['all_passed']}")
    return 0 if res["all_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
