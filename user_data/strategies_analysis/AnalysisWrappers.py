"""ANALYSIS-ONLY wrappers for Freqtrade's lookahead-analysis / recursive-analysis.

Those tools force `max_open_trades=-1` and a fixed 10k stake, which TradeMind's fail-closed risk gate
(correctly) refuses, so no trades would occur and no bias test could run. These subclasses inherit
the *exact* indicator, feature, target and signal code of the production strategies and bypass only
the stake/confirm risk gate. They live outside user_data/strategies (selected only via
--strategy-path user_data/strategies_analysis) and refuse to start outside backtest-type runmodes.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from freqtrade.enums import RunMode

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "strategies"))

from EmaBaselineStrategy import EmaBaselineStrategy  # noqa: E402
from TradeMindStrategy import TradeMindStrategy  # noqa: E402

_ALLOWED = (RunMode.BACKTEST, RunMode.HYPEROPT, RunMode.OTHER, RunMode.UTIL_NO_EXCHANGE, RunMode.UTIL_EXCHANGE)


class _SignalsOnlyMixin:
    def bot_start(self, **kwargs: Any) -> None:
        if self.dp is None or self.dp.runmode not in _ALLOWED:  # type: ignore[attr-defined]
            raise RuntimeError("analysis wrapper strategies must never run in dry-run or live mode")
        super().bot_start(**kwargs)  # type: ignore[misc]

    def custom_stake_amount(self, pair: str, current_time: Any, current_rate: float, proposed_stake: float,
                            *args: Any, **kwargs: Any) -> float:
        return proposed_stake

    def confirm_trade_entry(self, *args: Any, **kwargs: Any) -> bool:
        return True


class EmaBaselineSignalsOnly(_SignalsOnlyMixin, EmaBaselineStrategy):
    pass


class TradeMindSignalsOnly(_SignalsOnlyMixin, TradeMindStrategy):
    pass
