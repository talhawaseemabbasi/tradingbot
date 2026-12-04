#!/usr/bin/env python3
"""READ-ONLY reconciliation of the Binance spot TESTNET account after a testnet_check run.

Looks only at BTC/USDT and only at TEST-GENERATED orders (client ids starting with `tmtest` or `tmtn-`, the prefixes
used by scripts/testnet_check.py). Places, cancels or modifies nothing. Keys come from .env.testnet and are never
printed. Output (sanitized, no secrets): reports/testnet/testnet_reconcile_<UTC>.json

  .venv/bin/python scripts/testnet_reconcile.py --since 2026-12-04T21:00:00+00:00
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import testnet_check as T  # noqa: E402

PREFIXES = ("tmtest", "tmtn-")


def is_test(coid: str | None) -> bool:
    return bool(coid) and str(coid).startswith(PREFIXES)


def reconcile(ex: Any, since: datetime) -> dict[str, Any]:
    pair, base = T.PAIR, T.PAIR.split("/")[0]
    ms = int(since.timestamp() * 1000)
    orders = ex.fetch_orders(pair, ms, 1000)
    trades = ex.fetch_my_trades(pair, ms, 1000)
    test_orders = [o for o in orders if is_test(o.get("clientOrderId"))]
    test_ids = {str(o["id"]) for o in test_orders}
    test_trades = [t for t in trades if str(t.get("order")) in test_ids]
    bought = sum(float(t["amount"]) for t in test_trades if t["side"] == "buy")
    sold = sum(float(t["amount"]) for t in test_trades if t["side"] == "sell")
    fee_base = sum(float((t.get("fee") or {}).get("cost") or 0) for t in test_trades
                   if (t.get("fee") or {}).get("currency") == base)
    fee_quote = sum(float((t.get("fee") or {}).get("cost") or 0) for t in test_trades
                    if (t.get("fee") or {}).get("currency") == "USDT")
    net_base = bought - fee_base - sold
    open_orders = ex.fetch_open_orders(pair)
    bal = ex.fetch_balance()
    px = float(ex.fetch_ticker(pair)["last"])
    m = ex.market(pair)
    step = float(m["precision"]["amount"])
    min_cost = float((m["limits"]["cost"] or {}).get("min") or 5.0)
    tradable = net_base >= step and net_base * px >= min_cost
    return {
        "at": datetime.now(UTC).isoformat(timespec="seconds"), "since": since.isoformat(), "pair": pair,
        "orders_since_total": len(orders), "test_orders": [{
            "client_id_prefix": str(o.get("clientOrderId"))[:6], "side": o["side"], "type": o["type"], "status": o["status"],
            "amount": o["amount"], "filled": o["filled"], "price": o.get("price"), "average": o.get("average"),
            "time": o.get("datetime")} for o in test_orders],
        "test_fills": len(test_trades), "test_bought_base": bought, "test_sold_base": sold, "test_fees_base": fee_base,
        "test_fees_quote": fee_quote, "test_net_base_exposure": net_base,
        "test_net_base_value_usdt": net_base * px, "price": px,
        "open_orders_total": len(open_orders),
        "open_test_orders": [{"client_id_prefix": str(o.get("clientOrderId"))[:6], "side": o["side"], "amount": o["amount"]}
                             for o in open_orders if is_test(o.get("clientOrderId"))],
        "open_non_test_orders": sum(1 for o in open_orders if not is_test(o.get("clientOrderId"))),
        "account_balances_btc_usdt": {k: {"free": bal.get(k, {}).get("free"), "used": bal.get(k, {}).get("used")}
                                      for k in (base, "USDT")},
        "lot_step": step, "min_notional": min_cost,
        "residual_classification": ("none" if abs(net_base) < 1e-12 else "tradable exposure (>= step and >= min notional)"
                                    if tradable else "untradable dust (below lot step or below min notional)"),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", required=True)
    a = ap.parse_args()
    T.load_env_file(ROOT / ".env.testnet")
    ex = T.make_client()  # refuses unless sandbox endpoints are the testnet
    ex.load_markets()
    res = reconcile(ex, datetime.fromisoformat(a.since))
    out = ROOT / "reports" / "testnet" / f"testnet_reconcile_{res['at'][:16].replace(':', '').replace('-', '')}Z.json"
    out.write_text(json.dumps(res, indent=2, default=str) + "\n")
    print(json.dumps(res, indent=2, default=str))
    print(f"wrote {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
