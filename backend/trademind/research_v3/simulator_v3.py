"""V3 simulator = V2 execution model + a close-based trailing exit (path-dependent, conservative).

Trailing exit (pre-registered): at the close of bar e+k (k >= 1), if close < max(close[e .. e+k-1]) - trail_abs
(trail_abs fixed at the signal bar), exit at the open of bar e+k+1. Priority within a bar is unchanged:
gap -> stop -> take-profit -> close-based exits (signal / trailing) -> time.
"""

from __future__ import annotations

import numpy as np

from trademind.research.simulator import CostModel, Outcomes
from trademind.research.simulator import outcomes as outcomes_v2
from trademind.research_v3.strategies_v3 import SignalsV3


def outcomes_v3(o: np.ndarray, h: np.ndarray, lo: np.ndarray, c: np.ndarray, sig: SignalsV3, bars: np.ndarray,
                cost: CostModel, chunk: int = 20000) -> Outcomes:
    if sig.trail_abs is None:
        return outcomes_v2(o, h, lo, c, sig, bars, cost, chunk)
    n = len(o)
    bars = np.asarray(bars, dtype=np.int64)
    e = bars + 1 + cost.latency_bars
    ok = e < n
    bars, e = bars[ok], e[ok]
    H = int(sig.hold)
    stop_frac = sig.stop[bars]
    trail = sig.trail_abs[bars]
    entry_px = o[e]
    stop_px = entry_px * (1 - stop_frac)
    exit_bar = np.empty(len(e), dtype=np.int64)
    exit_px = np.empty(len(e))
    reason = np.empty(len(e), dtype=np.int8)
    k = np.arange(H)
    for s0 in range(0, len(e), chunk):
        sl = slice(s0, s0 + chunk)
        J = e[sl, None] + k[None, :]
        valid = n > J
        Jc = np.minimum(J, n - 1)
        Op, L, C = o[Jc], lo[Jc], c[Jc]
        sp = stop_px[sl, None]
        prev_max = np.maximum.accumulate(np.where(valid, C, -np.inf), axis=1)
        prev_max = np.concatenate([np.full((prev_max.shape[0], 1), np.inf), prev_max[:, :-1]], axis=1)  # bars e..e+k-1
        gap = (k[None, :] >= 1) & (sp >= Op) & valid
        stp = (sp >= L) & valid
        trl = (k[None, :] >= 1) & (prev_max - trail[sl, None] > C) & valid
        anyx = gap | stp | trl
        has = anyx.any(axis=1)
        first = np.argmax(anyx, axis=1)
        rows = np.arange(len(first))
        g, s_ = gap[rows, first], stp[rows, first]
        jb = e[sl] + first
        r = np.where(g, 0, np.where(s_, 1, 3))
        nxt = np.minimum(jb + 1, n - 1)
        px = np.where(g, o[np.minimum(jb, n - 1)], np.where(s_, stop_px[sl], np.where(jb + 1 < n, o[nxt], c[n - 1])))
        xb = np.where(r == 3, jb + 1, jb)
        tb = e[sl] + H
        r = np.where(has, r, np.where(tb < n, 4, 5))
        px = np.where(has, px, np.where(tb < n, o[np.minimum(tb, n - 1)], c[n - 1]))
        xb = np.where(has, xb, np.minimum(tb, n - 1))
        exit_bar[sl], exit_px[sl], reason[sl] = xb, px, r
    is_stop = (reason == 0) | (reason == 1)
    fill_px = np.where(is_stop, exit_px * (1 - cost.stop_extra), exit_px)
    ret = (fill_px * (1 - cost.per_side)) / (entry_px * (1 + cost.per_side)) - 1
    return Outcomes(bars, e, exit_bar, entry_px, fill_px, exit_px, reason, ret, stop_frac)
