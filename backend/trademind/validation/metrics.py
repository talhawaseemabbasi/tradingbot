"""Performance metrics computed from trade lists and mark-to-market equity curves.

Conventions (stated in every report):
* Returns are net of all modelled costs (fees both sides; spread/slippage folded into the fee).
* Sharpe/Sortino use DAILY returns of the mark-to-market equity curve, annualised with sqrt(365)
  (crypto trades every day), risk-free rate 0.
* Maximum drawdown is measured on the mark-to-market equity curve, not just at trade closes.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
import pandas as pd

ANNUALISATION_DAYS = 365


@dataclass
class TradeStats:
    trades: int
    wins: int
    losses: int
    win_rate: float | None
    avg_win: float | None
    avg_loss: float | None
    expectancy_abs: float | None
    expectancy_ratio: float | None
    profit_factor: float | None
    gross_profit: float
    gross_loss: float
    net_profit: float
    fees_paid: float
    avg_duration_minutes: float | None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def trade_stats(trades: pd.DataFrame) -> TradeStats:
    """``trades`` needs columns: profit_abs, profit_ratio, open_date, close_date; optional fees."""
    n = len(trades)
    if n == 0:
        return TradeStats(0, 0, 0, None, None, None, None, None, None, 0.0, 0.0, 0.0, 0.0, None)
    pa = trades["profit_abs"].astype(float)
    wins = pa[pa > 0]
    losses = pa[pa <= 0]
    gross_profit = float(wins.sum())
    gross_loss = float(-losses.sum())
    pf = None if gross_loss == 0 else gross_profit / gross_loss
    fees = float(trades["fees_abs"].sum()) if "fees_abs" in trades else 0.0
    dur = (pd.to_datetime(trades["close_date"]) - pd.to_datetime(trades["open_date"])).dt.total_seconds() / 60
    return TradeStats(
        trades=n,
        wins=int(len(wins)),
        losses=int(len(losses)),
        win_rate=len(wins) / n,
        avg_win=float(wins.mean()) if len(wins) else None,
        avg_loss=float(losses.mean()) if len(losses) else None,
        expectancy_abs=float(pa.mean()),
        expectancy_ratio=float(trades["profit_ratio"].astype(float).mean()),
        profit_factor=pf,
        gross_profit=gross_profit,
        gross_loss=gross_loss,
        net_profit=float(pa.sum()),
        fees_paid=fees,
        avg_duration_minutes=float(dur.mean()),
    )


def max_drawdown(equity: pd.Series) -> float:
    if equity.empty:
        return 0.0
    peak = equity.cummax()
    dd = (peak - equity) / peak
    return float(dd.max())


def daily_returns(equity: pd.Series) -> pd.Series:
    daily = equity.resample("1D").last().dropna()
    return daily.pct_change().dropna()


def sharpe(daily: pd.Series) -> float | None:
    if len(daily) < 2 or daily.std(ddof=1) == 0:
        return None
    return float(daily.mean() / daily.std(ddof=1) * math.sqrt(ANNUALISATION_DAYS))


def sortino(daily: pd.Series) -> float | None:
    if len(daily) < 2:
        return None
    downside = np.minimum(daily.to_numpy(), 0.0)
    dd = math.sqrt(float(np.mean(downside**2)))
    if dd == 0:
        return None
    return float(daily.mean() / dd * math.sqrt(ANNUALISATION_DAYS))


def mark_to_market_equity(
    trades: pd.DataFrame, closes: dict[str, pd.Series], starting_balance: float,
    index: pd.DatetimeIndex,
) -> pd.Series:
    """Equity at each timestamp in ``index`` = cash + value of open positions at that close.

    ``trades``: pair, open_date, close_date, amount, open_rate, stake_amount, profit_abs,
    fee_open (ratio). ``closes``: pair -> close price series indexed by candle *close* time.
    Realised P&L is booked at close_date; open positions are valued at the latest close price
    minus the entry fee already paid (exit fee is applied at close via profit_abs).
    """
    equity = pd.Series(starting_balance, index=index, dtype=float)
    for t in trades.itertuples(index=False):
        open_d = pd.Timestamp(t.open_date)
        close_d = pd.Timestamp(t.close_date)
        # Realised component from close onwards.
        equity.loc[equity.index >= close_d] += float(t.profit_abs)
        # Unrealised component while open.
        mask = (equity.index >= open_d) & (equity.index < close_d)
        if not mask.any():
            continue
        px = closes[t.pair].reindex(equity.index[mask], method="ffill")
        fee_open = float(getattr(t, "fee_open", 0.0) or 0.0)
        unreal = float(t.amount) * px - float(t.stake_amount) - float(t.stake_amount) * fee_open
        equity.loc[mask] += unreal.fillna(0.0).to_numpy()
    return equity


def exposure_fraction(trades: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp) -> float:
    """Fraction of wall-clock time with at least one open position."""
    if trades.empty or end <= start:
        return 0.0
    intervals = sorted(
        (max(pd.Timestamp(o), start), min(pd.Timestamp(c), end))
        for o, c in zip(trades["open_date"], trades["close_date"], strict=True)
    )
    covered = pd.Timedelta(0)
    cur_s, cur_e = None, None
    for s, e in intervals:
        if e <= s:
            continue
        if cur_e is None or s > cur_e:
            if cur_e is not None:
                covered += cur_e - cur_s
            cur_s, cur_e = s, e
        else:
            cur_e = max(cur_e, e)
    if cur_e is not None:
        covered += cur_e - cur_s
    return float(covered / (end - start))


def turnover(trades: pd.DataFrame, avg_equity: float, days: float) -> float | None:
    """Annualised turnover: traded notional (both legs) / average equity per year."""
    if avg_equity <= 0 or days <= 0:
        return None
    notional = 2.0 * float(trades["stake_amount"].sum()) if len(trades) else 0.0
    return notional / avg_equity * (ANNUALISATION_DAYS / days)


# ---------------------------------------------------------------- uncertainty
def circular_block_bootstrap(
    values: np.ndarray, stat: Any, block: int, n_boot: int = 2000, seed: int = 7,
) -> tuple[float, float, float] | None:
    """Returns (point, p2.5, p97.5) of ``stat`` under a circular block bootstrap.

    Blocks preserve short-range autocorrelation (volatility clustering) that an iid bootstrap
    would destroy, giving more honest (wider) intervals.
    """
    x = np.asarray(values, dtype=float)
    n = len(x)
    if n < max(10, 2 * block):
        return None
    rng = np.random.default_rng(seed)
    n_blocks = int(math.ceil(n / block))
    stats = np.empty(n_boot)
    for b in range(n_boot):
        starts = rng.integers(0, n, n_blocks)
        idx = (starts[:, None] + np.arange(block)[None, :]).ravel()[:n] % n
        stats[b] = stat(x[idx])
    point = float(stat(x))
    lo, hi = np.nanpercentile(stats, [2.5, 97.5])
    return point, float(lo), float(hi)


def _sharpe_arr(x: np.ndarray) -> float:
    sd = x.std(ddof=1)
    return float("nan") if sd == 0 else float(x.mean() / sd * math.sqrt(ANNUALISATION_DAYS))


def bootstrap_summary(daily: pd.Series, trade_returns: pd.Series, block_days: int = 10) -> dict[str, Any]:
    out: dict[str, Any] = {"method": f"circular block bootstrap, block={block_days} (days) / 5 (trades), n=2000"}
    s = circular_block_bootstrap(daily.to_numpy(), _sharpe_arr, block_days)
    out["sharpe_ci95"] = None if s is None else {"point": s[0], "lo": s[1], "hi": s[2]}
    r = circular_block_bootstrap(daily.to_numpy(), lambda a: float(np.prod(1 + a) - 1), block_days)
    out["net_return_ci95"] = None if r is None else {"point": r[0], "lo": r[1], "hi": r[2]}
    e = circular_block_bootstrap(trade_returns.to_numpy(), lambda a: float(a.mean()), 5)
    out["expectancy_ratio_ci95"] = None if e is None else {"point": e[0], "lo": e[1], "hi": e[2]}
    return out
