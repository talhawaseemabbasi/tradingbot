#!/usr/bin/env python3
"""Compare two backtest exports trade-by-trade (used to prove a refactor is behaviour-neutral).

  python scripts/compare_runs.py reports/runs/development/lgbm reports/runs/verify/lgbm_refactor
Exit 0 if pair, open/close time, exit reason and amounts match (prices within 1e-9 relative).
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from report import load_export  # noqa: E402


def main() -> int:
    a, b = (load_export(Path(p)) for p in sys.argv[1:3])
    if a is None or b is None:
        print("missing export")
        return 2
    ta = a["trades"].sort_values(["open_date", "pair"]).reset_index(drop=True)
    tb = b["trades"].sort_values(["open_date", "pair"]).reset_index(drop=True)
    print(f"A: {len(ta)} trades, net {ta['profit_abs'].sum():.6f}   B: {len(tb)} trades, net {tb['profit_abs'].sum():.6f}")
    if len(ta) != len(tb):
        print("DIFFERENT trade counts")
        return 1
    same = (
        (ta["pair"] == tb["pair"]).all()
        and (ta["open_date"] == tb["open_date"]).all()
        and (ta["close_date"] == tb["close_date"]).all()
        and (ta["exit_reason"] == tb["exit_reason"]).all()
        and np.allclose(ta["amount"], tb["amount"], rtol=1e-9)
        and np.allclose(ta["profit_abs"], tb["profit_abs"], rtol=1e-9, atol=1e-12)
    )
    print("IDENTICAL trades" if same else "DIFFERENT trades")
    return 0 if same else 1


if __name__ == "__main__":
    sys.exit(main())
