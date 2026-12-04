"""Candidate-model evaluation and promotion rules (pure functions).

Each retrain produces a *candidate*. It is evaluated on a chronological, purged evaluation window
that it never saw during fitting, against:
  * a naive baseline that predicts zero return (i.e. "no edge"), and
  * the incumbent model, evaluated on the SAME window (the incumbent never fit that window either,
    because it held out its own most recent window when it was trained).
Only if all rules pass is the candidate promoted; otherwise the incumbent is kept (rollback) and,
if the incumbent becomes too old, predictions are treated as invalid and entries stop.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np


@dataclass(frozen=True)
class PromotionRules:
    min_eval_rows: int = 300
    min_prediction_std: float = 1e-6
    min_ic: float = 0.0  # Spearman rank correlation of prediction vs realised label
    max_mae_ratio_vs_naive: float = 1.05  # candidate MAE may not be >5% worse than predicting 0
    incumbent_ic_tolerance: float = 0.02  # candidate IC may be at most this much below incumbent
    entry_threshold: float = 0.004  # same threshold the strategy uses (costs + margin)
    min_signal_rows_for_proxy: int = 5  # need some signals to judge the trading proxy


@dataclass
class EvalMetrics:
    rows: int
    ic: float | None
    mae: float | None
    naive_mae: float | None
    pred_std: float | None
    signal_rows: int
    signal_mean_label: float | None  # mean realised label where pred > threshold (trading proxy)
    finite: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class PromotionDecision:
    promote: bool
    reasons: list[str] = field(default_factory=list)
    candidate: dict[str, Any] | None = None
    incumbent: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _spearman(a: np.ndarray, b: np.ndarray) -> float | None:
    if len(a) < 3:
        return None
    ra = np.argsort(np.argsort(a)).astype(float)
    rb = np.argsort(np.argsort(b)).astype(float)
    if ra.std() == 0 or rb.std() == 0:
        return None
    return float(np.corrcoef(ra, rb)[0, 1])


def evaluate_predictions(pred: np.ndarray, label: np.ndarray, threshold: float) -> EvalMetrics:
    pred = np.asarray(pred, dtype=float).ravel()
    label = np.asarray(label, dtype=float).ravel()
    finite = bool(np.isfinite(pred).all())
    mask = np.isfinite(pred) & np.isfinite(label)
    p, y = pred[mask], label[mask]
    if len(p) == 0:
        return EvalMetrics(0, None, None, None, None, 0, None, finite)
    sig = p > threshold
    return EvalMetrics(
        rows=int(len(p)),
        ic=_spearman(p, y),
        mae=float(np.mean(np.abs(p - y))),
        naive_mae=float(np.mean(np.abs(y))),
        pred_std=float(p.std()),
        signal_rows=int(sig.sum()),
        signal_mean_label=float(y[sig].mean()) if sig.any() else None,
        finite=finite,
    )


def decide(candidate: EvalMetrics, incumbent: EvalMetrics | None, rules: PromotionRules) -> PromotionDecision:
    reasons: list[str] = []
    if not candidate.finite:
        reasons.append("non_finite_predictions")
    if candidate.rows < rules.min_eval_rows:
        reasons.append(f"too_few_eval_rows:{candidate.rows}<{rules.min_eval_rows}")
    if candidate.pred_std is None or candidate.pred_std < rules.min_prediction_std:
        reasons.append("degenerate_predictions")
    if candidate.ic is None or not math.isfinite(candidate.ic) or candidate.ic < rules.min_ic:
        reasons.append(f"ic_below_min:{candidate.ic}")
    if (
        candidate.mae is not None and candidate.naive_mae is not None and candidate.naive_mae > 0
        and candidate.mae / candidate.naive_mae > rules.max_mae_ratio_vs_naive
    ):
        reasons.append(f"mae_worse_than_naive:{candidate.mae / candidate.naive_mae:.3f}")
    if candidate.signal_rows >= rules.min_signal_rows_for_proxy and (
        candidate.signal_mean_label is not None and candidate.signal_mean_label <= 0
    ):
        reasons.append(f"signals_lose_on_eval_window:{candidate.signal_mean_label:.5f}")
    if incumbent is not None and incumbent.ic is not None and candidate.ic is not None:
        if candidate.ic < incumbent.ic - rules.incumbent_ic_tolerance:
            reasons.append(f"worse_than_incumbent:ic {candidate.ic:.4f} < {incumbent.ic:.4f}-tol")
    return PromotionDecision(
        promote=not reasons,
        reasons=reasons,
        candidate=candidate.to_dict(),
        incumbent=incumbent.to_dict() if incumbent else None,
    )
