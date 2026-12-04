"""Statistics for V2: block-bootstrap inference, multiple-testing control, deflated Sharpe ratio."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy import stats as sps

EULER = 0.5772156649


def _cbb_indices(n: int, block: int, rng: np.random.Generator) -> np.ndarray:
    nb = int(math.ceil(n / block))
    starts = rng.integers(0, n, nb)
    return ((starts[:, None] + np.arange(block)[None, :]).ravel()[:n]) % n


def bootstrap_mean(x: np.ndarray, block: int = 10, n_boot: int = 2000, seed: int = 11) -> dict[str, Any]:
    """Circular block bootstrap of the mean: 95% CI and one-sided p-value for H0: mean <= 0.

    The null distribution re-centres the series at zero (keeps its dependence and shape)."""
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    n = len(x)
    if n < max(10, 2 * block):
        return {"n": n, "mean": float(x.mean()) if n else None, "ci_lo": None, "ci_hi": None, "p_value": None}
    rng = np.random.default_rng(seed)
    means = np.empty(n_boot)
    null = np.empty(n_boot)
    xc = x - x.mean()
    for b in range(n_boot):
        idx = _cbb_indices(n, block, rng)
        means[b] = x[idx].mean()
        null[b] = xc[idx].mean()
    m = float(x.mean())
    lo, hi = np.percentile(means, [2.5, 97.5])
    p = (1 + np.sum(null >= m)) / (n_boot + 1)
    return {"n": n, "mean": m, "ci_lo": float(lo), "ci_hi": float(hi), "p_value": float(p)}


def holm(pvals: dict[str, float | None]) -> dict[str, float | None]:
    """Holm-Bonferroni adjusted p-values (family-wise error control). None stays None (not tested)."""
    tested = sorted(((k, v) for k, v in pvals.items() if v is not None), key=lambda kv: kv[1])
    m = len(tested)
    adj: dict[str, float | None] = {k: None for k in pvals}
    running = 0.0
    for i, (k, p) in enumerate(tested):
        running = max(running, min(1.0, (m - i) * p))
        adj[k] = running
    return adj


def sharpe(x: np.ndarray) -> float | None:
    x = np.asarray(x, dtype=float)
    if len(x) < 3 or x.std(ddof=1) == 0:
        return None
    return float(x.mean() / x.std(ddof=1))


def deflated_sharpe(x: np.ndarray, trial_sharpes: list[float], n_trials: int) -> dict[str, Any]:
    """Bailey & Lopez de Prado (2014) deflated Sharpe ratio on per-trade returns.

    SR0 = expected maximum Sharpe of `n_trials` unskilled strategies given the dispersion of the observed
    trial Sharpe ratios. Returns P(true SR > SR0) accounting for skewness/kurtosis and sample length."""
    x = np.asarray(x, dtype=float)
    sr = sharpe(x)
    if sr is None or len(trial_sharpes) < 2 or n_trials < 2:
        return {"sr": sr, "sr0": None, "dsr_prob": None}
    v = float(np.var([s for s in trial_sharpes if s is not None and np.isfinite(s)], ddof=1))
    z1 = sps.norm.ppf(1 - 1.0 / n_trials)
    z2 = sps.norm.ppf(1 - 1.0 / (n_trials * math.e))
    sr0 = math.sqrt(max(v, 0.0)) * ((1 - EULER) * z1 + EULER * z2)
    t = len(x)
    g3 = float(sps.skew(x))
    g4 = float(sps.kurtosis(x, fisher=False))
    denom = math.sqrt(max(1e-12, 1 - g3 * sr + (g4 - 1) / 4 * sr**2))
    prob = float(sps.norm.cdf((sr - sr0) * math.sqrt(t - 1) / denom))
    return {"sr": sr, "sr0": sr0, "dsr_prob": prob}


def random_benchmark_p(strategy_mean: float, random_means: np.ndarray) -> float:
    r = np.asarray(random_means, dtype=float)
    r = r[np.isfinite(r)]
    if len(r) == 0:
        return float("nan")
    return float((1 + np.sum(r >= strategy_mean)) / (len(r) + 1))


def profit_factor(x: np.ndarray) -> float | None:
    x = np.asarray(x, dtype=float)
    gl = -x[x < 0].sum()
    return None if gl == 0 else float(x[x > 0].sum() / gl)


def max_consecutive_losses(x: np.ndarray) -> int:
    best = cur = 0
    for v in np.asarray(x, dtype=float):
        cur = cur + 1 if v <= 0 else 0
        best = max(best, cur)
    return best


def equity_drawdown(r: np.ndarray) -> float:
    """Max drawdown of compounded equity from a time-ordered series of per-trade equity returns."""
    eq = np.cumprod(1 + np.asarray(r, dtype=float))
    if len(eq) == 0:
        return 0.0
    peak = np.maximum.accumulate(np.concatenate([[1.0], eq]))[1:]
    return float(np.max((peak - eq) / peak))
