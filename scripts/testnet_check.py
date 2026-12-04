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
    ("min_notional_rejected", "valid price (inside the band, on the tick) + minimum lot, notional < minimum -> exchange code -1013 NOTIONAL"),
    ("limit_order_lifecycle", "far-from-market limit buy with our clientOrderId: create -> fetch by clientOrderId -> cancel"),
    ("duplicate_client_id_rejected", "a second open order with the SAME clientOrderId is rejected (exchange says Duplicate)"),
    ("lookup_after_ambiguous_timeout", "an order can be found by clientOrderId alone (recovery path after a timeout)"),
    ("market_buy_and_exchange_stop", "tiny market buy, then a stop-loss-limit sell on the exchange, verify it is open, cancel it"),
    ("emergency_market_exit", "market-sell the test position back to USDT; no open orders remain"),
    ("journal_client_id_roundtrip", "TradeMind order journal assigns+records the client id; exchange echoes the same id"),
    ("journal_resolves_never_placed_order", "order that never reached Binance -> NOT_PLACED only after >= 3 lookups over >= 5 REAL minutes + history check"),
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


PREFIXES = ("tmtest", "tmtn-")  # every order this checker sends uses one of these client-id prefixes
TRACK_WINDOW = timedelta(hours=23)  # Binance allOrders time windows are limited; stay inside 24 h


def is_test(coid: Any) -> bool:
    return bool(coid) and str(coid).startswith(PREFIXES)


def floor_qty(ex: Any, qty: float, step: float) -> float:
    """Round DOWN to the lot step (ccxt truncates for Binance); 0 when below one step (never raises on dust)."""
    if qty < step - 1e-15:
        return 0.0
    return float(ex.amount_to_precision(PAIR, qty + 1e-15))


def exchange_error(e: BaseException) -> dict[str, Any]:
    """Sanitized error: exception class, Binance code and message only (never headers, URLs or keys)."""
    import re as _re

    msg = str(e)
    m = _re.search(r'"code"\s*:\s*(-?\d+)\s*,\s*"msg"\s*:\s*"([^"]*)"', msg)
    code, text = (int(m.group(1)), m.group(2)) if m else (None, msg.replace("binance ", "", 1)[:200])
    return {"type": type(e).__name__, "code": code, "msg": text[:200]}


def symbol_filters(ex: Any, symbol_id: str) -> dict[str, Any]:
    info = ex.public_get_exchangeinfo({"symbol": symbol_id})["symbols"][0]
    f = {x["filterType"]: x for x in info["filters"]}
    return {"tick": float(f["PRICE_FILTER"]["tickSize"]), "min_qty": float(f["LOT_SIZE"]["minQty"]),
            "step": float(f["LOT_SIZE"]["stepSize"]), "min_notional": float(f["NOTIONAL"]["minNotional"]),
            "bid_down": float(f["PERCENT_PRICE_BY_SIDE"]["bidMultiplierDown"]),
            "bid_up": float(f["PERCENT_PRICE_BY_SIDE"]["bidMultiplierUp"]),
            "market_lot": {k: f.get("MARKET_LOT_SIZE", {}).get(k) for k in ("minQty", "stepSize")}}


def test_exposure(ex: Any, since: datetime) -> dict[str, Any]:
    """Net base-asset position created by test-generated orders since `since` (fills minus base-denominated fees)."""
    base = PAIR.split("/")[0]
    ms = int(since.timestamp() * 1000)
    orders = ex.fetch_orders(PAIR, ms, 1000)
    ids = {str(o["id"]) for o in orders if is_test(o.get("clientOrderId"))}
    trades = [t for t in ex.fetch_my_trades(PAIR, ms, 1000) if str(t.get("order")) in ids]
    net = 0.0
    for t in trades:
        fee = t.get("fee") or {}
        fee_base = float(fee.get("cost") or 0) if fee.get("currency") == base else 0.0
        net += (float(t["amount"]) - fee_base) if t["side"] == "buy" else -float(t["amount"])
    open_test = [o for o in ex.fetch_open_orders(PAIR) if is_test(o.get("clientOrderId"))]
    return {"net_base": round(net, 12), "fills": len(trades), "test_orders": len(ids), "open_test_orders": len(open_test),
            "history_complete": len(orders) < 1000, "open_test_order_ids": [str(o["id"]) for o in open_test]}


def run(execute: bool, real_clock: bool = True) -> dict[str, Any]:
    if not execute:
        raise SystemExit("add --execute to place tiny TESTNET orders")
    sys.path.insert(0, str(ROOT / "backend"))
    from trademind.ft import order_journal as OJ

    ex = make_client()
    started = datetime.now(UTC)
    res: dict[str, Any] = {"started_at": started.isoformat(), "exchange": "binance spot TESTNET",
                           "scope": "exchange API behaviour + TradeMind order-journal reconciliation against the real API "
                                    "semantics, via ccxt. NOT the Freqtrade production order loop (see docs/TESTNET_SETUP.md).",
                           "clock_mode": "real" if real_clock else "simulated", "checks": {}, "completed": False}

    def rec(name: str, ok: bool, detail: Any) -> None:
        res["checks"][name] = {"ok": bool(ok), "detail": detail}
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {str(detail)[:150]}", flush=True)

    def attempt(name: str, fn: Any) -> Any:
        try:
            return fn()
        except Exception as e:  # noqa: BLE001 - record and continue; cleanup runs in `finally`
            rec(name, False, {"error": exchange_error(e)})
            return None

    rec("sandbox_guard", True, "sandbox mode on; spot endpoints on testnet.binance.vision")
    m: dict[str, Any] = {}
    base = PAIR.split("/")[0]
    window_start = started - TRACK_WINDOW
    try:
        ex.load_markets()
        m = ex.market(PAIR)
        flt = symbol_filters(ex, m["id"])
        res["symbol_filters"] = flt
        prior = test_exposure(ex, window_start)  # test-generated exposure left by earlier runs (e.g. dust)
        res["prior_test_exposure"] = prior
        acct = ex.private_get_account()
        rec("permissions", bool(acct.get("canTrade")), {"canTrade": acct.get("canTrade"), "accountType": acct.get("accountType")})
        px = float(ex.fetch_ticker(PAIR)["last"])
        avg = float(ex.public_get_avgprice({"symbol": m["id"]})["price"])

        def min_notional() -> None:
            # Price well inside the PERCENT_PRICE_BY_SIDE band and on the tick; quantity = LOT_SIZE minimum (on the step):
            # ONLY the NOTIONAL filter can fail. The exchange must reject it with -1013 "Filter failure: NOTIONAL".
            price = float(ex.price_to_precision(PAIR, avg * 0.9))
            qty = float(ex.amount_to_precision(PAIR, flt["min_qty"]))
            notional = price * qty
            ok_price = flt["bid_down"] * avg < price < flt["bid_up"] * avg
            detail = {"price": price, "qty": qty, "notional": round(notional, 4), "min_notional": flt["min_notional"],
                      "price_within_band": ok_price}
            if not ok_price or notional >= flt["min_notional"]:
                rec("min_notional_rejected", False, {**detail, "error": "test order not constructed as intended"})
                return
            try:
                o = ex.create_order(PAIR, "limit", "buy", qty, price, {"newClientOrderId": cid()})
                ex.cancel_order(o["id"], PAIR)
                rec("min_notional_rejected", False, {**detail, "error": "order below minimum notional was ACCEPTED"})
            except Exception as e:  # noqa: BLE001
                err = exchange_error(e)
                rec("min_notional_rejected", err["code"] == -1013 and "NOTIONAL" in err["msg"].upper(), {**detail, "rejection": err})
        attempt("min_notional_rejected", min_notional)

        lim_px = float(ex.price_to_precision(PAIR, max(px * 0.7, flt["bid_down"] * avg * 1.05)))
        amt = float(ex.amount_to_precision(PAIR, (flt["min_notional"] * 1.5) / lim_px))

        def lifecycle() -> None:
            c1 = cid()
            o = ex.create_order(PAIR, "limit", "buy", amt, lim_px, {"newClientOrderId": c1})
            found = ex.fetch_order(o["id"], PAIR)
            rec("limit_order_lifecycle", found["status"] == "open", {"status": found["status"], "qty": amt, "price": lim_px})
            try:
                ex.create_order(PAIR, "limit", "buy", amt, lim_px, {"newClientOrderId": c1})
                rec("duplicate_client_id_rejected", False, "duplicate clientOrderId accepted")
            except Exception as e:  # noqa: BLE001
                err = exchange_error(e)
                rec("duplicate_client_id_rejected", "DUPLICATE" in err["msg"].upper(), {"rejection": err})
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
            j.set_state(row["coid"], OJ.TRACKED, datetime.now(UTC))  # it is ours and handled: keep it out of later checks
            rec("journal_client_id_roundtrip", ok, {"journal_state": row["state"], "client_id_matches": o.get("clientOrderId") == row["coid"]})
        attempt("journal_client_id_roundtrip", journal_roundtrip)

        def journal_not_placed() -> None:
            # A journaled order whose request never reached Binance. Production rule: >= 3 not-found lookups, each
            # >= 60 s apart, spanning >= 5 min, plus a clean order-history check. With real_clock the waits are REAL.
            t0 = datetime.now(UTC)
            coid = j.new_coid()
            j.begin(coid, PAIR, "buy", "market", amt, None, "entry", t0)
            j.set_state(coid, OJ.AMBIGUOUS, t0)
            states, ev = [], []
            offsets = (61, 122, 183, 365)
            for off in offsets:
                if real_clock:
                    time.sleep(max(0.0, (t0 + timedelta(seconds=off) - datetime.now(UTC)).total_seconds()))
                    now = datetime.now(UTC)
                else:
                    now = t0 + timedelta(seconds=off)
                ev += [e["kind"] for e in OJ.reconcile(ex, j, set(), now, settle_s=60)]
                states.append(j.get(coid)["state"])
            final = j.get(coid)
            premature = OJ.NOT_PLACED in states[:-1]
            elapsed = (datetime.now(UTC) - t0).total_seconds()
            rec("journal_resolves_never_placed_order", final["state"] == OJ.NOT_PLACED and not premature,
                {"clock": "real" if real_clock else "simulated", "real_elapsed_s": round(elapsed),
                 "states_after_each_lookup": states, "not_found_count": final["not_found_count"], "events": ev})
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
            buy_qty = float(ex.amount_to_precision(PAIR, flt["min_notional"] * 1.6 / px))
            mb = ex.create_order(PAIR, "market", "buy", buy_qty, None, {"newClientOrderId": cid()})
            time.sleep(1)
            o = ex.fetch_order(mb["id"], PAIR)
            filled = float(o.get("filled") or 0)
            fills = [t for t in ex.fetch_my_trades(PAIR, int(started.timestamp() * 1000) - 60_000, 1000)
                     if str(t.get("order")) == str(mb["id"])]
            fee_base = sum(float((t.get("fee") or {}).get("cost") or 0) for t in fills
                           if (t.get("fee") or {}).get("currency") == base)
            # Sell exactly what the tests hold: this buy (net of base fees) + earlier test dust, rounded DOWN to the step.
            holding = filled - fee_base + max(0.0, prior["net_base"])
            sell_amt = floor_qty(ex, holding, flt["step"])
            stop_px = float(ex.price_to_precision(PAIR, px * 0.95))
            st = ex.create_order(PAIR, "STOP_LOSS_LIMIT", "sell", sell_amt, float(ex.price_to_precision(PAIR, stop_px * 0.99)),
                                 {"stopPrice": stop_px, "newClientOrderId": cid()})
            st_open = ex.fetch_order(st["id"], PAIR)["status"] == "open"
            ex.cancel_order(st["id"], PAIR)
            rec("market_buy_and_exchange_stop", filled > 0 and st_open,
                {"filled": filled, "fee_base": fee_base, "stop_qty": sell_amt, "stop_open": st_open})
            ex.create_order(PAIR, "market", "sell", sell_amt, None, {"newClientOrderId": cid()})
            time.sleep(1)
            left = [x for x in ex.fetch_open_orders(PAIR) if is_test(x.get("clientOrderId"))]
            rec("emergency_market_exit", len(left) == 0, {"sold": sell_amt, "open_test_orders_left": len(left)})
        attempt("market_buy_and_exchange_stop", stop_and_exit)
        res["completed"] = True
    except Exception as e:  # noqa: BLE001
        rec("run_aborted", False, {"error": exchange_error(e)})
    finally:  # leave the testnet account clean: only TEST-GENERATED orders and exposure are touched
        res["cleanup"] = cleanup(ex, window_start, m)
    res["finished_at"] = datetime.now(UTC).isoformat()
    res["all_passed"] = (res["completed"] and all(c["ok"] for c in res["checks"].values())
                         and res["cleanup"].get("status") in ("clean", "dust_only") and res["clock_mode"] == "real")
    return res


def cleanup(ex: Any, since: datetime, m: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {"cancelled_test_orders": 0, "sold_back_base": 0.0}
    try:
        for o in ex.fetch_open_orders(PAIR):
            if is_test(o.get("clientOrderId")):  # never touch orders this checker did not create
                ex.cancel_order(o["id"], PAIR)
                out["cancelled_test_orders"] += 1
        exp = test_exposure(ex, since)
        net = exp["net_base"]
        px = float(ex.fetch_ticker(PAIR)["last"])
        step = float(m["precision"]["amount"]) if m else 1e-5
        min_cost = float((m.get("limits", {}).get("cost", {}) or {}).get("min") or 5.0) if m else 5.0
        if net >= step and net * px >= min_cost:  # tradable test exposure left: sell it once, rounded down
            q = floor_qty(ex, net, step)
            ex.create_order(PAIR, "market", "sell", q, None, {"newClientOrderId": cid()})
            out["sold_back_base"] = q
            time.sleep(1)
            exp = test_exposure(ex, since)
            net = exp["net_base"]
        out["remaining_test_exposure_base"] = net
        out["remaining_test_exposure_usdt"] = round(net * px, 4)
        out["open_test_orders_after"] = exp["open_test_orders"]
        tradable = net >= step and net * px >= min_cost
        out["status"] = ("unresolved" if exp["open_test_orders"] or tradable or net < -1e-12 or not exp["history_complete"]
                         else "clean" if abs(net) < 1e-12 else "dust_only")
        if out["status"] == "dust_only":
            out["dust_note"] = (f"{net:.8f} {PAIR.split('/')[0]} (~{net * px:.2f} USDT) test-generated, below lot step "
                                f"{step} or min notional {min_cost}: not sellable on its own")
    except Exception as e:  # noqa: BLE001
        out["status"] = "unresolved"
        out["error"] = exchange_error(e)
    return out


def write(res: dict[str, Any], name: str) -> Path:
    out = ROOT / "reports" / "testnet" / name
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=2, default=str) + "\n")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["plan", "public", "run"])
    ap.add_argument("--execute", action="store_true")
    ap.add_argument("--simulated-clock", action="store_true",
                    help="development only: the never-placed check uses simulated time (all_passed is then always false)")
    a = ap.parse_args()
    if a.cmd == "plan":
        for name, desc in CHECKS:
            print(f"  {name:36} {desc}")
        print("  (takes about 7 minutes: the never-placed reconciliation check waits real time, >= 5 min)")
        return 0
    if a.cmd == "public":
        r = {"at": datetime.now(UTC).isoformat(), **public_check()}
        print(json.dumps(r, indent=2))
        print(f"wrote {write(r, 'testnet_public.json').relative_to(ROOT)} (no keys used, no orders placed)")
        return 0
    load_env_file(ROOT / ".env.testnet")
    res = run(a.execute, real_clock=not a.simulated_clock)
    print(f"cleanup: {res['cleanup']}")
    print(f"wrote {write(res, 'testnet_check.json').relative_to(ROOT)}  all_passed={res['all_passed']}")
    return 0 if res["all_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
