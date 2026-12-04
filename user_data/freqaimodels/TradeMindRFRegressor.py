"""Random Forest regressor (comparison model) with the same TradeMind evaluation/promotion gate.

Hyperparameters come from ``freqai.rf_training_parameters`` (falls back to conservative defaults);
``model_training_parameters`` is LightGBM-specific and is not passed to scikit-learn.
"""

from __future__ import annotations

from typing import Any

from sklearn.ensemble import RandomForestRegressor

from trademind.ft.freqai_model import TradeMindPurgedRegressor

RF_DEFAULTS = {"n_estimators": 150, "max_depth": 8, "min_samples_leaf": 100, "max_features": 0.3,
               "n_jobs": 4, "random_state": 42}


class TradeMindRFRegressor(TradeMindPurgedRegressor):
    def fit(self, data_dictionary: dict[str, Any], dk: Any, **kwargs: Any) -> Any:
        params = {**RF_DEFAULTS, **(self.freqai_info.get("rf_training_parameters") or {})}
        model = RandomForestRegressor(**params)
        model.fit(
            data_dictionary["train_features"],
            data_dictionary["train_labels"].to_numpy().ravel(),
            sample_weight=data_dictionary["train_weights"],
        )
        return model
