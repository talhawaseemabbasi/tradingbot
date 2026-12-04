# V3 research protocol: profitability validation (pre-registered)

* **Machine-readable protocol:** `config/research_v3.json`, committed in `be20688` **before any V3 experiment was run**.
  The V3 research results, Freqtrade runs and forward experiments all come from later commits.
* **Continues V2.** Multiple-testing control is cumulative: the 71 V2 candidates keep their recorded p-values, and
  the 6 V3 candidates are added to the same Holm family (m = 77). V2 statuses are not relabelled.
* **The locked holdout is untouched.** It runs from 2025-06-01T00:00Z to 2026-12-04T00:00Z. It may be opened only
  for a frozen candidate that passes every development gate, **and** only with the owner's explicit authorization.
  Data after 2026-12-04T00:00Z belongs to prospective (forward) experiments only.

## 1. What V3 tests

| candidate | definition |
|---|---|
| BO_V3@1h, BO_V3@4h | Walk-forward (13 six-month blocks, 2019-01 → 2025-06, 7-day embargo, training from 2018-01) over the bounded C3 breakout grid: Donchian n ∈ {20, 55} × exit ∈ {Donchian n/2, 3×ATR trailing} × higher-timeframe trend filter ∈ {off, on} × quality filter ∈ {off, on} = **16 configs per timeframe**. Fixed: volume z ≥ 1.5, 2×ATR stop, 0.1 ATR false-break buffer, ATR14 > ATR50, 100-bar time limit. |
| PORT_EQ_RISK | C_breakout@1h + C_breakout@4h + D_momentum@4h, each using its V2 walk-forward configs. 0.5% risk per trade, ≤ 2 positions, ≤ 1% aggregate open risk, one position per pair. Conflicts go to the earliest entry; ties go to 4h breakout > 4h momentum > 1h breakout. |
| PORT_4H | C_breakout@4h + D_momentum@4h, same rules |
| PORT_V3 | BO_V3@4h + BO_V3@1h, same rules |
| PORT_EQ_RISK_RELMOM | PORT_EQ_RISK, plus an entry is taken only if the pair's 30-bar return (on the member's timeframe) is ≥ the other pair's |

The trial count for the deflated Sharpe ratio is fixed at **301** (V2 trials plus every V3 grid point and candidate).

## 2. Gates (unchanged from V2, plus a parity gate)

* At least 200 OOS trades.
* Holm-adjusted p < 0.05 for positive expectancy (circular block bootstrap, block 10, **10 000** draws, seed 23).
* PF ≥ 1.5; max DD ≤ 10%; positive expectancy at 2× costs.
* Beats random entries (p < 0.05, where computable).
* ≥ 60% of blocks positive; regime stability; both pairs positive; DSR ≥ 0.95.
* **Dual evaluation:** every candidate is scored on (a) the research simulator and (b) the Freqtrade production
  path. The production path runs TradeMindV2Strategy with 15m execution and the real risk engine with paper limits,
  except that the permanent drawdown halt is removed for measurement. Max stop is 5% for 1h and 8% for 4h/mixed. The
  same per-block configs are replayed as registry entries with active windows in one continuous backtest, 2019-01-01 →
  2025-06-01. A candidate passes only if **both** pass every gate, and Holm uses the **larger** of the two raw p-values.
* **Parity gate:** Freqtrade's mean per-trade return must be ≥ 70% of the research mean, and ≥ 80% of research
  entries must be matched within one strategy bar. Otherwise the candidate FAILS (unexplained execution difference).
* **Stop rule:** if no V3 candidate passes, optimisation stops. No new grid points, families or filters are added to
  the development data, and only prospective research continues.

## 3. Pre-registered methodological correction: deflated Sharpe

V2's DSR estimated the cross-trial variance of Sharpe ratios from all trials. Trials with few trades have noisy
Sharpe estimates, which inflates SR0 and makes the gate practically impossible for low-frequency strategies.
V2's C_breakout@4h, for example, had DSR = 1.6e-8 even though its other statistics were strong. V3 de-noises the variance
by subtracting the mean sampling variance (1/nᵢ) of the trials, floored at 0. The same correction applies to every V3
candidate, and V2 statuses are **not** relabelled. The correction was registered before any V3 result existed.

## 4. Implementation choices made after registration (before the results they affect)

| # | choice | why |
|---|---|---|
| 1 | Trailing exit: at the close of bar e+k (k ≥ 1), exit at the next open if close < max(close[e..e+k−1]) − 3×ATR14 (ATR fixed at the signal bar). Within a bar, stop and gap come before close-based exits. | The literal pre-registered definition; production `_trail_hit` is tested to fire on the same bar as the research simulator (`test_freqtrade_trailing_exit_matches_research_bar`). |
| 2 | Portfolio random benchmark = count-weighted mean of member-wise random-entry draws (200 draws). Cross-member pair conflicts are ignored. | The V2 benchmark is defined per timeframe. Mixed-timeframe portfolios need a composite, and this is an approximation, labelled as such in the results. |
| 3 | The Freqtrade side uses a virtual wallet of 1 000 USDT. | Research returns are risk-sized fractions of equity. A larger wallet avoids exchange-minimum skips that a 100 USDT wallet would add for 4h stops, so it isolates execution parity. Small-account effects are reported separately (account-size simulation). |
| 4 | Parity "matched within one bar": a Freqtrade entry on the same pair within ±1 strategy-timeframe bar of the research entry. | Direct reading of the rule. |
| 5 | DSR trial list: every V2 config and candidate Sharpe plus all 32 V3 grid points, with trade counts for the de-noising term. N = 301 is used as registered. | As registered. |

No gate, threshold, grid point or candidate was added, removed or changed after V3 results were seen.

## 5. Forward (prospective) experiments

These are four isolated Freqtrade **dry-run** accounts (100 USDT virtual each, own DB, state, risk configuration and
frozen registry), started 2026-12-04T19:10:29Z. The start times and config/code fingerprints are in
`reports/research_v3/forward_ledger.json`. Configurations are frozen with SHA-256 hashes, and the bot refuses an
edited entry. A change means a new version (`_v2`) with a new start time. The minimum observation is 90 days. These
accounts are **experimental paper** evidence. They never count as approved production validation and never promote a
strategy automatically. Details: `reports/FORWARD_EXPERIMENTS.md`.

## 6. Holdout boundary audit

`scripts/v3_holdout_audit.py` → `reports/research_v3/holdout_audit.json`:
* development OHLCV is byte-identical to the V2 hashes;
* V3 markets end before 2025-06-01;
* every cached research trade and every V3 Freqtrade backtest trade closes before the holdout start;
* no holdout result exists;
* the forward experiments started after the prospective boundary.

Disclosures (the full text is in the audit file) cover the raw data files containing holdout candles, live indicator
warm-up on recent candles, and the BTC price the agent observed in December 2026.
