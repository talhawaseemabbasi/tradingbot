#!/usr/bin/env python3
"""V3 Phase 3: trade-by-trade reconciliation of the research simulator vs the Freqtrade production path.

Config: C_breakout 1h n=55 vz_min=1.5 stop_atr=2.0, 2021-01-01 -> 2025-06-01, 0.15%/side.
Runs compared:
  research          research simulator (0.15%/side + 0.05% extra stop slippage)
  research_nostopx  same trades re-priced without the extra stop slippage (cost-matched to Freqtrade's --fee)
  ft_prefix         Freqtrade BEFORE the stop fix (reports/runs/crosscheck)
  ft_A              Freqtrade AFTER the fix, pure execution (no cooldown / daily-loss pause / DD halt)
  ft_B              Freqtrade AFTER the fix, production paper risk rules (cooldown, 2% daily loss; no permanent DD halt)
Output: reports/EXECUTION_PARITY_REPORT.md, reports/research_v3/parity.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

import report  # noqa: E402

from trademind.research.simulator import CostModel, reprice  # noqa: E402

RUNS = {"ft_prefix": ROOT / "reports/runs/crosscheck/results", "ft_A": ROOT / "reports/runs/parity/A_pure_execution/results",
        "ft_B": ROOT / "reports/runs/parity/B_production_rules/results"}
REASON_MAP = {"stop_loss": "stop", "trailing_stop_loss": "stop", "stoploss_on_exchange": "stop", "stop_gap_exit": "stop",
              "strategy_exit_signal": "signal", "time_limit": "time", "force_exit": "end", "take_profit": "take_profit"}


def research() -> pd.DataFrame:
    r = pd.read_parquet(ROOT / "reports/runs/crosscheck/research_trades.parquet")
    r["ret_nostopx"] = reprice(r, CostModel(0.0015, 0.0))
    r["reason_n"] = r["reason"].replace({"gap_stop": "stop"})
    return r


def ft(path: Path) -> pd.DataFrame:
    t = report.load_export(path)["trades"].copy()
    t["reason_n"] = t["exit_reason"].map(REASON_MAP).fillna(t["exit_reason"])
    t["stop_dist"] = 1 - t["stop_loss_abs"] / t["open_rate"]
    return t


def compare(rs: pd.DataFrame, f: pd.DataFrame) -> dict[str, Any]:
    rs = rs.assign(key=rs["pair"] + "|" + rs["entry_time"].astype(str))
    f = f.assign(key=f["pair"] + "|" + f["open_date"].astype(str))
    m = f.merge(rs, on="key", suffixes=("_ft", "_rs"))
    entry_bp = (m["open_rate"] / m["entry_px"] - 1) * 1e4
    stop_bp = (m["stop_dist"] - m["stop_frac"]) * 1e4
    same_reason = (m["reason_n_ft"] == m["reason_n_rs"])
    exit_dt_h = (m["close_date"] - m["exit_time"]).dt.total_seconds() / 3600
    ret_diff = m["profit_ratio"] - m["ret_nostopx"]
    fee_ft = (m["fee_open"] + m["fee_close"]).mean()
    rs_only = rs[~rs["key"].isin(f["key"])]
    ft_only = f[~f["key"].isin(rs["key"])]
    reason_x = pd.crosstab(m["reason_n_rs"], m["reason_n_ft"]).to_dict()
    return {
        "freqtrade_trades": int(len(f)), "research_trades": int(len(rs)), "matched_exact_entry": int(len(m)),
        "matched_share_of_research": float(len(m) / len(rs)),
        "entry_price_diff_bp": {"median": float(entry_bp.median()), "max_abs": float(entry_bp.abs().max())},
        "stop_distance_diff_bp": {"median": float(stop_bp.median()), "p05": float(stop_bp.quantile(.05)), "p95": float(stop_bp.quantile(.95))},
        "same_exit_reason_share": float(same_reason.mean()),
        "exit_time_diff_hours": {"median": float(exit_dt_h.median()), "share_identical": float((exit_dt_h.abs() < 1e-6).mean())},
        "matched_return_diff_vs_cost_matched_research_bp": {"mean": float(ret_diff.mean() * 1e4), "median": float(ret_diff.median() * 1e4)},
        "matched_same_sign_share": float((np.sign(m["profit_ratio"]) == np.sign(m["ret_nostopx"])).mean()),
        "matched_return_corr": float(np.corrcoef(m["profit_ratio"], m["ret_nostopx"])[0, 1]),
        "mean_return_per_trade": {"freqtrade": float(f["profit_ratio"].mean()), "research": float(rs["ret_net"].mean()),
                                  "research_cost_matched": float(rs["ret_nostopx"].mean())},
        "freqtrade_vs_research_ratio": float(f["profit_ratio"].mean() / rs["ret_net"].mean()),
        "freqtrade_vs_cost_matched_ratio": float(f["profit_ratio"].mean() / rs["ret_nostopx"].mean()),
        "fee_rate_round_trip_freqtrade": float(fee_ft),
        "research_only_trades": int(len(rs_only)), "research_only_mean_ret": float(rs_only["ret_net"].mean()) if len(rs_only) else None,
        "freqtrade_only_trades": int(len(ft_only)), "freqtrade_only_mean_ret": float(ft_only["profit_ratio"].mean()) if len(ft_only) else None,
        "exit_reason_crosstab_research_to_freqtrade": reason_x,
        "freqtrade_exit_reasons": f["exit_reason"].value_counts().to_dict(),
        "worst_mismatches": m.assign(diff_bp=ret_diff * 1e4).sort_values("diff_bp")[
            ["key", "reason_n_rs", "reason_n_ft", "ret_nostopx", "profit_ratio", "diff_bp"]].head(8).to_dict("records"),
    }


def main() -> int:
    rs = research()
    out = {k: compare(rs, ft(p)) for k, p in RUNS.items() if any(p.glob("backtest-result-*.zip"))}
    (ROOT / "reports/research_v3").mkdir(parents=True, exist_ok=True)
    (ROOT / "reports/research_v3/parity.json").write_text(json.dumps(out, indent=2, default=str))
    L = ["# Execution parity report — research simulator vs Freqtrade production path", "",
         "Configuration: Donchian breakout 1h (n = 55, volume z ≥ 1.5, 2 × ATR stop, exit < prior 27-bar low, 100-bar time limit), "
         "BTC/USDT + ETH/USDT, 2021-01-01 → 2025-06-01 (development data only), 0.15 % per side. Freqtrade runs execute on 15m "
         "candles with the real TradeMind risk engine (`TradeMindV2Strategy`); the research simulator executes on 1h bars.", "",
         "| Metric | Freqtrade before fix | Freqtrade after fix (A: pure execution) | Freqtrade after fix (B: production risk rules) |",
         "|---|---|---|---|"]
    keys = [k for k in ("ft_prefix", "ft_A", "ft_B") if k in out]

    def row(label: str, fn: Any) -> None:
        L.append(f"| {label} | " + " | ".join(fn(out[k]) if k in out else "—" for k in ("ft_prefix", "ft_A", "ft_B")) + " |")

    row("Trades (Freqtrade / research)", lambda d: f"{d['freqtrade_trades']} / {d['research_trades']}")
    row("Research entries matched exactly (pair + timestamp)", lambda d: f"{d['matched_exact_entry']} ({d['matched_share_of_research']:.1%})")
    row("Entry price difference (median / max, bp)", lambda d: f"{d['entry_price_diff_bp']['median']:.2f} / {d['entry_price_diff_bp']['max_abs']:.2f}")
    row("Stop distance Freqtrade − research (median bp of price)", lambda d: f"{d['stop_distance_diff_bp']['median']:.2f}")
    row("Same exit reason (matched)", lambda d: f"{d['same_exit_reason_share']:.1%}")
    row("Identical exit timestamp (matched)", lambda d: f"{d['exit_time_diff_hours']['share_identical']:.1%}")
    row("Matched return diff vs cost-matched research (mean bp)", lambda d: f"{d['matched_return_diff_vs_cost_matched_research_bp']['mean']:.2f}")
    row("Matched same outcome sign / correlation", lambda d: f"{d['matched_same_sign_share']:.1%} / {d['matched_return_corr']:.3f}")
    row("Mean net return per trade: Freqtrade", lambda d: f"{d['mean_return_per_trade']['freqtrade'] * 100:.3f}%")
    row("Mean net return per trade: research (as run / cost-matched)", lambda d: f"{d['mean_return_per_trade']['research'] * 100:.3f}% / {d['mean_return_per_trade']['research_cost_matched'] * 100:.3f}%")
    row("Freqtrade ÷ research mean (as run / cost-matched)", lambda d: f"{d['freqtrade_vs_research_ratio']:.1%} / {d['freqtrade_vs_cost_matched_ratio']:.1%}")
    row("Research-only trades (mean return)", lambda d: f"{d['research_only_trades']} ({(d['research_only_mean_ret'] or 0) * 100:.3f}%)")
    row("Freqtrade-only trades (mean return)", lambda d: f"{d['freqtrade_only_trades']} ({(d['freqtrade_only_mean_ret'] or 0) * 100:.3f}%)")
    L += ["", "## Findings", "",
          "1. **Implementation defect (fixed in `be20688`)** — `custom_stoploss` used Freqtrade's `stoploss_from_open()` with "
          "the fee-inclusive `current_profit`. That helper treats the profit as a pure price ratio, so every stop was placed "
          "≈ 2 × 0.15 % ≈ 30 bp tighter than the stop the risk engine sized for (median stop distance 1.72 % → ~17 % tighter). "
          "Effect: more and earlier stop-outs and lower returns (the \"~27 % lower\" V2 observation). Now the stop is set as an "
          "absolute price `open × (1 − stop)` via `stoploss_from_absolute()`; regression tests pin it.",
          "2. **Entries are identical** — same timestamp (signal on the 1h close → next 15m open = next 1h open) and identical price.",
          "3. **Cost-model difference by design** — the research simulator charges an extra 0.05 % adverse slippage on stop exits; "
          "Freqtrade's `--fee 0.0015` does not. The \"cost-matched\" research column removes that term to compare like with like; "
          "the research simulator is the more conservative of the two on stops.",
          "4. **Granularity difference by design** — Freqtrade evaluates stops/exits on 15m candles, the simulator on 1h bars "
          "with a stop-first rule. Residual exit-reason/timestamp differences after the fix come from this and from Freqtrade's "
          "optimistic same-candle handling of raised stops.",
          "5. **Risk-rule difference by design** — run B applies the live risk engine (3-loss 24 h cooldown, 2 % daily loss pause, "
          "1 % aggregate risk), which skips some research trades; run A removes those rules to isolate the execution engine.", "",
          "Exit-reason cross-tab (research → Freqtrade, matched trades) and the worst individual mismatches are in "
          "`reports/research_v3/parity.json`.", ""]
    if "ft_A" in out:
        a = out["ft_A"]
        ok = a["freqtrade_vs_cost_matched_ratio"] >= 0.7 and a["matched_share_of_research"] >= 0.8
        L += [f"**Parity verdict (pure execution, after fix): {'WITHIN' if ok else 'OUTSIDE'} the pre-registered parity tolerance** "
              f"(Freqtrade mean ≥ 70 % of cost-matched research mean: {a['freqtrade_vs_cost_matched_ratio']:.1%}; entries matched ≥ 80 %: "
              f"{a['matched_share_of_research']:.1%}).", ""]
    (ROOT / "reports/EXECUTION_PARITY_REPORT.md").write_text("\n".join(L) + "\n")
    for k in keys:
        d = out[k]
        print(k, "trades", d["freqtrade_trades"], "matched", d["matched_exact_entry"], f"{d['matched_share_of_research']:.1%}",
              "stopdiff", round(d["stop_distance_diff_bp"]["median"], 2), "same_reason", f"{d['same_exit_reason_share']:.1%}",
              "mean ft", f"{d['mean_return_per_trade']['freqtrade']:.5f}", "rs", f"{d['mean_return_per_trade']['research']:.5f}",
              "rs_cm", f"{d['mean_return_per_trade']['research_cost_matched']:.5f}", "ratio_cm", f"{d['freqtrade_vs_cost_matched_ratio']:.1%}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
