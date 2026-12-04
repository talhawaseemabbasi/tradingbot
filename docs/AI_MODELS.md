# AI models

## Models compared
Logistic regression, Random Forest, LightGBM and XGBoost (all installed with Freqtrade/FreqAI). Ridge regression
is the linear baseline in the signal study. **CatBoost** was not evaluated: it adds a dependency and was only to be
justified if the other tree models showed a signal. **LSTM/GRU/neural networks** follow a pre-registered rule: only if a
simple model shows a Holm-significant signal that also clears costs. Reinforcement learning is excluded.

## Studies (`backend/trademind/research/ml_v2.py`)
| Study | Question | Design |
|---|---|---|
| **S** signal study (diagnostic) | Do models forecast forward returns out of sample? | Ridge + LightGBM; 5m/15m/1h/4h × horizons 1/4/8/16 candles; rolling 730-day training; 13 OOS blocks; Spearman IC per block, t-test, Holm across 32 cells; cost-hurdle analysis |
| **F1** direct AI strategy | Can predictions be traded directly? | Calibrated logistic classifier P(net return > 0) ≥ 0.55, or LightGBM regression of net return > 0.10%; exit after the horizon or at a 2 ATR stop |
| **F2** meta-labelling | Can ML filter deterministic candidates? | Candidates from families A–E (permissive configs). Model predicts P(trade wins after costs). Accept if calibrated P ≥ training breakeven win rate + 5 percentage points. Compared with the same candidates unfiltered. |

Hygiene: chronological splits, purge/embargo (labels must resolve before block start − 7 days), redundant-feature
pruning (|ρ| > 0.95) on training rows only, median imputation and scaling fitted on training rows only, isotonic
calibration fitted on the last 20% of each training window (never on test data). Calibrated probabilities are
reported with Brier skill versus the base rate; **a probability is not a guarantee**.

Results: [reports/OVERFITTING_ANALYSIS.md](../reports/OVERFITTING_ANALYSIS.md) (signal study, calibration, features)
and [reports/STRATEGY_COMPARISON.md](../reports/STRATEGY_COMPARISON.md) (F1/F2 trading results).

## Production model management (FreqAI champion/challenger)
`TradeMindLGBMRegressor` (`backend/trademind/ft/freqai_model.py`), running in the `tradebot-ai-shadow` container (never trades):
* retrains every 24h on a rolling 90-day window; the candidate is fit on the first ~83 days;
* evaluated on the most recent 7 days (purged, unseen) against the zero-return naive baseline **and the incumbent
  on the same days**. The incumbent must not have been fit on that window (causal guard);
* promoted only if predictions are finite and non-degenerate, IC ≥ 0, MAE ≤ 1.05 × naive, signals don't lose on the
  window, and it is not worse than the incumbent;
* a rejected candidate means FreqAI keeps the incumbent (rollback). With no approved model there are no predictions. Retries back off for 6h;
* expiry: predictions are invalid after 72h without a new approved model; out-of-distribution rows are rejected;
* every candidate is versioned in `user_data/models/<identifier>/trademind_registry.jsonl` (data range, hashes,
  hyperparameters, library versions, metrics, decision); a degradation monitor (scheduler) can suspend approved V2
  strategies whose paper results deteriorate.
* The system never rewrites its code, never changes risk limits, and never adds a strategy. New strategies and model families
  need research validation and owner approval.
