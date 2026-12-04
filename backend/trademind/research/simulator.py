"""Conservative vectorised trade simulator (single pair, long-only, one position at a time).

Execution model (pre-registered, config/research_v2.json):
* signal on the close of bar s -> market entry at open of bar e = s + 1 (+ latency bars in stress)
* per side all-in cost c (fee + half-spread + slippage) charged once on entry and once on exit
* bar-by-bar exit checks in this priority (worst case first):
    1. gap: from the 2nd bar, an open at/below the stop exits at that open (minus stop slippage)
    2. stop: low <= stop -> exit at the stop (minus stop slippage)
    3. take-profit: high >= target -> exit at the target (never better)
    4. exit signal on bar close -> exit at next open
    5. time limit -> exit at the open after `hold` bars
  If a bar touches stop and target, the stop wins (ambiguous intrabar order resolved pessimistically).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from trademind.research.features_v2 import TF_MINUTES
from trademind.research.strategies_v2 import Signals

REASONS = np.array(["gap_stop", "stop", "take_profit", "signal", "time", "end"])


@dataclass(frozen=True)
class CostModel:
    per_side: float = 0.0015
    stop_extra: float = 0.0005
    latency_bars: int = 0
    missed_fill_rate: float = 0.0
    seed: int = 3

    def scaled(self, mult: float) -> CostModel:
        return CostModel(self.per_side * mult, self.stop_extra * mult, self.latency_bars, self.missed_fill_rate, self.seed)


@dataclass
class Outcomes:
    """Outcome of a hypothetical entry for every candidate signal bar (vectorised)."""
    signal_bar: np.ndarray
    entry_bar: np.ndarray
    exit_bar: np.ndarray  # bar index on/after which the position is flat
    entry_px: np.ndarray
    exit_px: np.ndarray  # fill price after adverse stop slippage
    exit_raw: np.ndarray  # stop/target/open price before stop slippage (for cost re-pricing)
    reason: np.ndarray  # index into REASONS
    ret_net: np.ndarray
    stop: np.ndarray


def outcomes(o: np.ndarray, h: np.ndarray, lo: np.ndarray, c: np.ndarray, sig: Signals, bars: np.ndarray,
             cost: CostModel, chunk: int = 20000) -> Outcomes:
    n = len(o)
    bars = np.asarray(bars, dtype=np.int64)
    e = bars + 1 + cost.latency_bars
    ok = e < n
    bars, e = bars[ok], e[ok]
    H = int(sig.hold)
    stop_frac = sig.stop[bars]
    entry_px = o[e]
    stop_px = entry_px * (1 - stop_frac)
    tp_px = entry_px * (1 + sig.tp_r * stop_frac) if sig.tp_r else np.full(len(e), np.inf)
    exit_bar = np.empty(len(e), dtype=np.int64)
    exit_px = np.empty(len(e))
    reason = np.empty(len(e), dtype=np.int8)
    xs = sig.exit if sig.exit is not None else np.zeros(n, dtype=bool)
    k = np.arange(H)
    for s0 in range(0, len(e), chunk):
        sl = slice(s0, s0 + chunk)
        J = e[sl, None] + k[None, :]
        valid = n > J
        Jc = np.minimum(J, n - 1)
        Op, Hh, L, X = o[Jc], h[Jc], lo[Jc], xs[Jc]
        sp, tp = stop_px[sl, None], tp_px[sl, None]
        gap = (k[None, :] >= 1) & (sp >= Op) & valid
        stp = (sp >= L) & valid
        tpp = (Hh >= tp) & valid
        sgn = X & valid
        anyx = gap | stp | tpp | sgn
        has = anyx.any(axis=1)
        first = np.argmax(anyx, axis=1)
        rows = np.arange(len(first))
        g, s_, t_ = gap[rows, first], stp[rows, first], tpp[rows, first]
        jb = e[sl] + first
        r = np.where(g, 0, np.where(s_, 1, np.where(t_, 2, 3)))
        px = np.where(g, o[np.minimum(jb, n - 1)], np.where(s_, stop_px[sl], np.where(t_, tp_px[sl], np.nan)))
        xb = np.where(r == 3, jb + 1, jb)
        # Signal exits fill at the next open (or last close if the data ends).
        sig_rows = r == 3
        nxt = np.minimum(jb + 1, n - 1)
        px = np.where(sig_rows, np.where(jb + 1 < n, o[nxt], c[n - 1]), px)
        # No exit within the holding period -> time exit at the open after `hold` bars.
        tb = e[sl] + H
        r = np.where(has, r, np.where(tb < n, 4, 5))
        px = np.where(has, px, np.where(tb < n, o[np.minimum(tb, n - 1)], c[n - 1]))
        xb = np.where(has, xb, np.minimum(tb, n - 1))
        exit_bar[sl], exit_px[sl], reason[sl] = xb, px, r
    is_stop = (reason == 0) | (reason == 1)
    fill_px = np.where(is_stop, exit_px * (1 - cost.stop_extra), exit_px)
    ret = (fill_px * (1 - cost.per_side)) / (entry_px * (1 + cost.per_side)) - 1
    return Outcomes(bars, e, exit_bar, entry_px, fill_px, exit_px, reason, ret, stop_frac)


def select_non_overlapping(out: Outcomes, allowed: np.ndarray | None = None) -> np.ndarray:
    """Indices into `out` of trades actually taken (one position at a time, in signal order)."""
    idx = np.argsort(out.signal_bar, kind="stable")
    taken = []
    flat_after = -1
    for i in idx:
        if allowed is not None and not allowed[i]:
            continue
        if out.entry_bar[i] > flat_after:
            taken.append(i)
            flat_after = out.exit_bar[i]
    return np.asarray(taken, dtype=np.int64)


def missed_mask(n: int, rate: float, seed: int, salt: int = 0) -> np.ndarray:
    if rate <= 0:
        return np.ones(n, dtype=bool)
    rng = np.random.default_rng(seed + salt)
    return rng.random(n) >= rate


def trades_frame(out: Outcomes, take: np.ndarray, dates: pd.Series, tf: str, pair: str, tag: str) -> pd.DataFrame:
    step = np.timedelta64(TF_MINUTES[tf], "m")
    d = pd.to_datetime(dates, utc=True).dt.tz_localize(None).to_numpy()  # naive UTC datetime64
    eb, xb = out.entry_bar[take], out.exit_bar[take]
    exit_known = np.where(np.isin(out.reason[take], [3, 4, 5]), d[np.minimum(xb, len(d) - 1)],
                          d[np.minimum(xb, len(d) - 1)] + step)
    return pd.DataFrame({
        "pair": pair, "tf": tf, "tag": tag,
        "signal_time": pd.to_datetime(d[out.signal_bar[take]] + step, utc=True),  # decision = signal bar close
        "entry_time": pd.to_datetime(d[eb], utc=True), "exit_time": pd.to_datetime(exit_known, utc=True),
        "signal_bar": out.signal_bar[take], "entry_px": out.entry_px[take], "exit_px": out.exit_px[take],
        "exit_raw": out.exit_raw[take],
        "stop_frac": out.stop[take], "reason": REASONS[out.reason[take]], "ret_net": out.ret_net[take],
        "bars_held": xb - eb,
    })


def sized_return(ret_net: np.ndarray | pd.Series, stop_frac: np.ndarray | pd.Series, per_side: float,
                 risk: float = 0.005, max_exposure: float = 0.5) -> np.ndarray:
    """Per-trade P&L as a fraction of equity under 0.5% risk sizing (position = risk / (stop + 2c), capped)."""
    stake = np.minimum(risk / (np.asarray(stop_frac) + 2 * per_side), max_exposure)
    return stake * np.asarray(ret_net)


def reprice(trades: pd.DataFrame, cost: CostModel) -> np.ndarray:
    """Net returns of the SAME trades under a different cost model (stress tests)."""
    is_stop = trades["reason"].isin(["gap_stop", "stop"]).to_numpy()
    fill = np.where(is_stop, trades["exit_raw"].to_numpy() * (1 - cost.stop_extra), trades["exit_raw"].to_numpy())
    return (fill * (1 - cost.per_side)) / (trades["entry_px"].to_numpy() * (1 + cost.per_side)) - 1
