"""LightGBM regressor with TradeMind purged evaluation + promotion gate (see trademind.ft.freqai_model)."""

from __future__ import annotations

from typing import Any

from lightgbm import LGBMRegressor

from trademind.ft.freqai_model import TradeMindPurgedRegressor


class TradeMindLGBMRegressor(TradeMindPurgedRegressor):
    def fit(self, data_dictionary: dict[str, Any], dk: Any, **kwargs: Any) -> Any:
        model = LGBMRegressor(**self.model_training_parameters)
        model.fit(
            X=data_dictionary["train_features"],
            y=data_dictionary["train_labels"].to_numpy().ravel(),
            sample_weight=data_dictionary["train_weights"],
        )
        return model
