"""FreqAI regression base with purged chronological evaluation, a candidate-promotion gate,
out-of-distribution rejection and registry metadata. Verified against FreqAI in Freqtrade 2026.11.

How it maps onto FreqAI behaviour (read from source):
* Live: training runs in a background loop; if ``train`` raises, FreqAI logs it and KEEPS the
  previously loaded model (the incumbent). We raise ``CandidateRejected`` when a candidate fails
  the gate -> automatic rollback. The incumbent ages; once older than ``expiration_hours`` FreqAI
  returns ``do_predict=0`` and the strategy additionally checks ``max_model_age_hours``.
* Backtest: if ``train`` raises, FreqAI appends neutral predictions with ``do_predict=0`` for that
  window -> no entries in that window (more conservative than live, documented).
* FreqAI already computes backtest targets on data strictly before each training cutoff, so labels
  cannot leak across the train/backtest boundary. Inside the training window we additionally purge
  rows whose label resolves after the evaluation-window start, so the evaluation window is truly
  unseen by the fitted model (no early stopping on it either).
* Feature/label scaling pipelines are fit on the fitting rows only, then applied to evaluation rows.
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import cloudpickle
import numpy as np
import pandas as pd
from freqtrade.exchange import timeframe_to_seconds
from freqtrade.freqai.base_models.BaseRegressionModel import BaseRegressionModel
from freqtrade.freqai.data_kitchen import FreqaiDataKitchen

from trademind.models.promotion import EvalMetrics, PromotionRules, decide, evaluate_predictions
from trademind.models.registry import ModelRegistry, hash_frame, library_versions
from trademind.risk.config import load_risk_config

logger = logging.getLogger(__name__)


class CandidateRejected(RuntimeError):
    """Raised from train() so FreqAI keeps the incumbent (live) / emits no predictions (backtest)."""


def _safe(pair: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", pair)


class TradeMindPurgedRegressor(BaseRegressionModel):
    # Process-wide incumbents keyed by (identifier, pair). Persisted to disk outside backtesting.
    _incumbents: dict[tuple[str, str], dict[str, Any]] = {}

    # ------------------------------------------------------------------ settings
    def _tm(self) -> dict[str, Any]:
        return (self.config.get("trademind") or {}).get("model") or {}

    def _rules(self) -> PromotionRules:
        tm = self.config.get("trademind") or {}
        risk = load_risk_config(tm.get("risk_config", "config/risk.example.json"))
        margin = float((tm.get("strategy") or {}).get("entry_margin", 0.001))
        promo = dict(self._tm().get("promotion") or {})
        return PromotionRules(entry_threshold=risk.costs.round_trip + margin, **promo)

    def _registry(self, dk: FreqaiDataKitchen) -> ModelRegistry:
        return ModelRegistry(Path(dk.full_path))

    def fit(self, data_dictionary: dict[str, Any], dk: FreqaiDataKitchen, **kwargs: Any) -> Any:  # pragma: no cover
        raise NotImplementedError

    def extract_data_and_train_model(self, new_trained_timerange: Any, pair: str, strategy: Any,
                                     dk: FreqaiDataKitchen, data_load_timerange: Any) -> Any:
        """Live: honour the retrain backoff BEFORE FreqAI loads data and engineers features. Without this, a
        pair with no approved model would redo the full data pipeline every loop just to be rejected."""
        if self.live:
            last = self._registry(dk).last_rejection(pair)
            backoff = timedelta(hours=float(self._tm().get("retrain_backoff_hours", 6)))
            now = datetime.now(UTC)
            if last is not None and now - last < backoff:
                seen = getattr(self, "_tm_backoff_logged", {})
                if now - seen.get(pair, datetime.min.replace(tzinfo=UTC)) > timedelta(minutes=30):
                    logger.info("%s: candidate rejected at %s; next retrain attempt after %s (no model -> no predictions)",
                                pair, last.isoformat(), (last + backoff).isoformat())
                    seen[pair] = now
                    self._tm_backoff_logged = seen
                return None
        return super().extract_data_and_train_model(new_trained_timerange, pair, strategy, dk, data_load_timerange)

    # ------------------------------------------------------------------ training
    def train(self, unfiltered_df: pd.DataFrame, pair: str, dk: FreqaiDataKitchen, **kwargs: Any) -> Any:
        """Thin wrapper: all heavy work happens in ``_train_candidate`` so that, when a candidate is
        rejected, the exception traceback (which FreqAI logs with exc_info and Freqtrade keeps in a
        1000-record in-memory log buffer) references only this small frame - not the training data."""
        model, reason = self._train_candidate(unfiltered_df, pair, dk)
        del unfiltered_df
        if model is None:
            raise CandidateRejected(reason)
        return model

    def _train_candidate(self, unfiltered_df: pd.DataFrame, pair: str, dk: FreqaiDataKitchen) -> tuple[Any | None, str]:
        tm = self._tm()
        registry = self._registry(dk)
        identifier = str(self.freqai_info.get("identifier"))
        if self.live:
            last = registry.last_rejection(pair)
            backoff = timedelta(hours=float(tm.get("retrain_backoff_hours", 6)))
            if last is not None and datetime.now(UTC) - last < backoff:
                return None, f"{pair}: retrain backoff active after rejection at {last.isoformat()}"

        features, labels = dk.filter_features(unfiltered_df, dk.training_features_list, dk.label_list,
                                              training_filter=True)
        dates = pd.to_datetime(unfiltered_df.loc[features.index, "date"], utc=True)
        tf = timedelta(seconds=timeframe_to_seconds(self.config["timeframe"]))
        horizon = int(self.freqai_info["feature_parameters"]["label_period_candles"])
        window_end = pd.Timestamp(unfiltered_df["date"].iloc[-1]).tz_convert("UTC") + tf
        eval_start = window_end - timedelta(days=float(tm.get("eval_days", 7)))
        label_known_at = dates + (horizon + 1) * tf

        keep = label_known_at <= window_end
        fit_mask = (keep & (label_known_at <= eval_start)).to_numpy()
        eval_mask = (keep & (dates >= eval_start)).to_numpy()
        purged = int(len(features) - fit_mask.sum() - eval_mask.sum())

        X_fit, y_fit = features[fit_mask], labels[fit_mask]
        X_eval, y_eval = features[eval_mask], labels[eval_mask]
        min_fit = int(tm.get("min_fit_rows", 1000))
        if len(X_fit) < min_fit:
            return None, f"{pair}: only {len(X_fit)} fit rows (< {min_fit})"
        logger.info("%s: fit rows %d (to %s), eval rows %d (%s -> %s), purged %d", pair, len(X_fit),
                    eval_start, len(X_eval), eval_start, window_end, purged)

        wf = float(self.freqai_info["feature_parameters"].get("weight_factor", 0) or 0)
        w_fit = dk.set_weights_higher_recent(len(X_fit)) if wf > 0 else np.ones(len(X_fit))
        w_eval = np.ones(len(X_eval))
        dd = dk.build_data_dictionary(X_fit, X_eval, y_fit, y_eval, w_fit, w_eval)
        if not self.freqai_info.get("fit_live_predictions_candles", 0) or not self.live:
            dk.fit_labels()
        dk.feature_pipeline = self.define_data_pipeline(threads=dk.thread_count)
        dk.label_pipeline = self.define_label_pipeline(threads=dk.thread_count)
        raw_eval_X = dd["test_features"].copy()
        raw_eval_y = dd["test_labels"].to_numpy().ravel().astype(float)

        dd["train_features"], dd["train_labels"], dd["train_weights"] = dk.feature_pipeline.fit_transform(
            dd["train_features"], dd["train_labels"], dd["train_weights"])
        dd["train_labels"], _, _ = dk.label_pipeline.fit_transform(dd["train_labels"])
        # The evaluation window is never given to fit() (no early stopping / selection on it).
        dd["test_features"] = dd["train_features"].iloc[:0]
        dd["test_labels"] = dd["train_labels"].iloc[:0]
        dd["test_weights"] = np.ones(0)

        model = self.fit(dd, dk)

        rules = self._rules()
        cand_metrics = self._evaluate(model, dk.feature_pipeline, dk.label_pipeline, list(dk.label_list),
                                      raw_eval_X, raw_eval_y, rules)
        key = (identifier, pair)
        incumbent = self._load_incumbent(key, dk)
        inc_metrics: EvalMetrics | None = None
        inc_note = "no incumbent"
        if incumbent is not None and not (incumbent.get("fit_end") and
                                          pd.Timestamp(incumbent["fit_end"]) <= eval_start):
            # Causal guard: the incumbent must not have been FIT on any part of this evaluation window
            # (e.g. a model left over from a later backtest in the same process). Ignore it otherwise.
            inc_note = f"incumbent ignored (fit_end {incumbent.get('fit_end')} > eval_start {eval_start})"
            incumbent = None
        if incumbent is not None:
            if list(incumbent["features"]) == list(raw_eval_X.columns):
                inc_metrics = self._evaluate(incumbent["model"], incumbent["feature_pipeline"],
                                             incumbent["label_pipeline"], incumbent["labels"],
                                             raw_eval_X, raw_eval_y, rules)
                inc_note = f"incumbent window_end {incumbent['window_end']}"
            else:
                inc_note = "incumbent feature set differs; compared against naive baseline only"
        decision = decide(cand_metrics, inc_metrics, rules)

        payload = {
            "identifier": identifier,
            "model_class": type(self).__name__,
            "trained_ts": int(window_end.timestamp()),
            "window_start": str(dates.iloc[0]) if len(dates) else None,
            "window_end": window_end.isoformat(),
            "eval_start": eval_start.isoformat(),
            "fit_rows": int(len(X_fit)),
            "eval_rows": int(len(X_eval)),
            "purged_rows": purged,
            "n_features": int(X_fit.shape[1]),
            "feature_hash": hash_frame(pd.DataFrame(columns=list(X_fit.columns))),
            "data_hash": hash_frame(unfiltered_df[["date", "open", "high", "low", "close", "volume"]]),
            "label": list(dk.label_list),
            "label_horizon_candles": horizon,
            "hyperparameters": self.model_training_parameters,
            "versions": library_versions(),
            "candidate_metrics": decision.candidate,
            "incumbent_metrics": decision.incumbent,
            "incumbent_note": inc_note,
            "reasons": decision.reasons,
            "runmode": "live" if self.live else "backtest",
        }
        if not decision.promote:
            registry.record(pair, "rejected", payload)
            self._notify("model_candidate_rejected", f"{pair}: {decision.reasons}")
            return None, f"{pair}: candidate rejected: {decision.reasons}"

        # Out-of-distribution bounds on the *transformed* fitting features.
        q = float(tm.get("ood_quantile", 0.005))
        Xf = np.asarray(dd["train_features"], dtype=float)
        model.tm_ood = {
            "lo": np.nanquantile(Xf, q, axis=0),
            "hi": np.nanquantile(Xf, 1 - q, axis=0),
            "max_frac": float(tm.get("ood_max_frac", 0.15)),
            "columns": list(getattr(dd["train_features"], "columns", [])),
        }
        model.tm_approved = True
        model.tm_window_end = window_end.isoformat()
        registry.record(pair, "promoted", payload)
        self._notify("model_promoted", f"{pair}: candidate promoted (eval IC {decision.candidate.get('ic') if decision.candidate else None})")
        self._store_incumbent(key, dk, {
            "model": model, "feature_pipeline": dk.feature_pipeline, "label_pipeline": dk.label_pipeline,
            "features": list(raw_eval_X.columns), "labels": list(dk.label_list), "window_end": window_end.isoformat(),
            "fit_end": eval_start.isoformat(),
        })
        return model, "promoted"

    def _evaluate(self, model: Any, feature_pipeline: Any, label_pipeline: Any, labels: list[str],
                  X_raw: pd.DataFrame, y: np.ndarray, rules: PromotionRules) -> EvalMetrics:
        if len(X_raw) == 0:
            return evaluate_predictions(np.array([]), np.array([]), rules.entry_threshold)
        Xt, outliers, _ = feature_pipeline.transform(X_raw.copy(), outlier_check=True)
        pred = np.reshape(model.predict(Xt), (-1, len(labels)))
        pred_df, _, _ = label_pipeline.inverse_transform(pd.DataFrame(pred, columns=labels))
        p = pred_df.to_numpy()[:, 0].astype(float)
        mask = np.asarray(outliers).astype(bool)
        return evaluate_predictions(p[mask], y[mask], rules.entry_threshold)

    def _notify(self, kind: str, msg: str) -> None:
        if not self.live:
            return
        try:
            from trademind.notify import Notifier

            if not hasattr(self, "_tm_notifier"):
                mode = (self.config.get("trademind") or {}).get("mode", "paper")
                self._tm_notifier = Notifier(mode)
            self._tm_notifier.send(kind, msg)
        except Exception:
            logger.exception("model notification failed")

    # ------------------------------------------------------------------ incumbents
    def _incumbent_path(self, key: tuple[str, str], dk: FreqaiDataKitchen) -> Path:
        return Path(dk.full_path) / f"tm_incumbent_{_safe(key[1])}.pkl"

    def _load_incumbent(self, key: tuple[str, str], dk: FreqaiDataKitchen) -> dict[str, Any] | None:
        if key in self._incumbents:
            return self._incumbents[key]
        if self.live:
            p = self._incumbent_path(key, dk)
            if p.exists():
                try:
                    with p.open("rb") as fh:
                        inc = cloudpickle.load(fh)
                    self._incumbents[key] = inc
                    return inc
                except Exception:
                    logger.exception("could not load incumbent bundle %s", p)
        return None

    def _store_incumbent(self, key: tuple[str, str], dk: FreqaiDataKitchen, bundle: dict[str, Any]) -> None:
        self._incumbents[key] = bundle
        if self.live:
            p = self._incumbent_path(key, dk)
            tmp = p.with_suffix(".tmp")
            with tmp.open("wb") as fh:
                cloudpickle.dump(bundle, fh)
            tmp.replace(p)

    # ------------------------------------------------------------------ prediction
    def predict(self, unfiltered_df: pd.DataFrame, dk: FreqaiDataKitchen, **kwargs: Any) -> tuple[pd.DataFrame, Any]:
        pred_df, do_predict = super().predict(unfiltered_df, dk, **kwargs)
        do_predict = np.asarray(do_predict).astype(int).copy()
        model = self.model
        if not getattr(model, "tm_approved", False):
            logger.warning("model for %s lacks TradeMind approval -> predictions invalid", dk.pair)
            do_predict[:] = 0
        else:
            ood = getattr(model, "tm_ood", None)
            X = dk.data_dictionary["prediction_features"]
            if ood is not None and len(X):
                Xa = np.asarray(X[ood["columns"]] if ood["columns"] and hasattr(X, "columns") else X, dtype=float)
                frac = ((Xa < ood["lo"]) | (Xa > ood["hi"])).mean(axis=1)
                do_predict = np.where(frac > ood["max_frac"], 0, do_predict)
        dk.do_predict = do_predict
        return pred_df, do_predict
