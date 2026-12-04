# V4 operational readiness: autonomous operations, forward validation, real-money readiness

Status as of 2026-12-04 ~20:45 UTC (day 0 of the forward experiments). Every number below was measured. Nothing in
V4 is evidence of profitability.

**Verdict: NOT READY for real money.** The bot runs safely in paper mode with automated monitoring. No strategy is
validated, exchange-side execution is unverified, and live eligibility is **NOT ELIGIBLE** (4 of 20 requirements PASS,
6 FAIL, 10 PENDING). The V3 research stop rule was respected: no historical optimisation, no new indicators or models,
gates unchanged, holdout not opened.

## 1. Experiment accounts (experimental paper, SIMULATED, 100 USDT virtual each)

| account | strategy actually running (frozen registry) | started (UTC) | config hash |
|---|---|---|---|
| EXP_BO1H_v1 | V2 `C_breakout` 1h: Donchian 55, volume z >= 1.5, 2xATR stop | 2026-12-04 19:10 | befbe78e6d6b |
| EXP_BO4H_v1 | V2 `C_breakout` 4h: Donchian 20, volume z >= 1.5, **3xATR stop** | 2026-12-04 19:10 | f6c83f43acfe |
| EXP_MOM4H_v1 | V2 `D_momentum` 4h: ROC 48, z >= 2.0, 3xATR stop | 2026-12-04 19:10 | 4c90ae6173be |
| EXP_ADAPT4H_v1 | V2 adaptive 4h: A_trend (sideways), C_breakout (bull, sideways), D_momentum (bull), E_pullback (bull) | 2026-12-04 19:10 | 99dea7a2a556 |
| **EXP_BO4H_V3_v1** (new) | **V3 `C3_breakout` 4h** = BO_V3@4h's last-development-block selection: n=20, Donchian-half exit, no HTF filter, no quality filter, 2xATR stop, ATR14 > ATR50, 0.1 ATR buffer | 2026-12-04 20:12:46 | 04438780ddb0 |

* **EXP_BO4H_v1 was running the V2 rule, not BO_V3@4h.** BO_V3@4h therefore had no forward evidence until
  EXP_BO4H_V3_v1. It was pre-registered (commit 4ed335e) before it started, so it is not a duplicate.
* The new account crash-looped for about 2 minutes at start, because its state directory did not exist. The start
  time was not moved; the gap is below the 15-minute downtime threshold and is disclosed in the ledger. The builder now
  creates the directory.
* Two logged code updates under running experiments (PROTOCOL_CHANGES #10). Backtests of the four existing accounts
  produced identical trades with the old and new code (98 / 36 / 15 / 49; `reports/research_v4/equivalence.json`).
* At the time of writing: every account `running`, 0 closed and 0 open trades, total equity 100.00 USDT (99.00 USDT
  tradable basis + 1.00 reserve shown separately, not as a loss), downtime 0 h, decision coverage 100%.

## 2. Prospective validation system

* **Per account:** starting capital, total / tradable / available / reserved equity, in-position capital, realized and
  unrealized P&L, net return, fees, closed trades, wins and losses, win rate, profit factor, expectancy, per-trade and
  daily Sharpe, max drawdown (total-equity basis), exposure, current market regime per pair, strategy version, frozen
  hashes and code fingerprint, execution quality (simulated fill vs requested price, exit reasons), observation days,
  downtime and outages, and decision coverage (share of closed 15-minute candles the bot evaluated).
* Statistics below the pre-registered minimum sample are **null with a reason** (for example, "needs >= 10 closed
  trades (has 0)") in the API, the dashboard and the reports.
* **Schedule** (`config/prospective_v4.json`): daily operations, weekly and monthly descriptive summaries, a day-90
  operational review, non-binding futility looks at 30 / 60 / 120 / 200 trades, and **one** confirmatory test per
  account (alpha 0.01, Bonferroni over 5) at a power-based trade count: BO1H 420, BO4H 200, MOM4H 350, ADAPT4H 460,
  BO4H_V3 200. No interim p-values. Each checkpoint is evaluated once and appended to
  `reports/research_v4/checkpoint_log.json`.
* **Time to evidence (estimates):** about 0.9–5.8 trades a month. Day 90 brings about 3–17 trades per account. The
  confirmatory tests are about 6 years (BO1H), 7.6–7.9 years (both 4h breakouts), 13 years (ADAPT) and 33 years (MOM4H)
  away at current frequency. Forward evidence alone will not validate a strategy soon.

## 3. Execution reliability (`reports/EXECUTION_RELIABILITY.md`)

A live-only write-ahead order journal gives every order a TradeMind client id. Ambiguous orders are resolved from the
exchange's records by client id and **never resent**:
* an order that never arrived → resolved automatically and entries resume;
* an orphan open order → cancelled automatically;
* an orphan fill → entries blocked and the operator alerted, with an interactive `tm.py resolve-order`;
* journal failure → entries refused, exits still sent.

Balance and exchange-stop checks run every 15 minutes, with a two-observation rule. There are 24 adversarial tests.
**Unverified:** the journal inside a live Freqtrade process, Freqtrade's live order loop, exchange-stop handling, and
real fills.

## 4. Testnet

PENDING: it needs testnet keys you create (`docs/TESTNET_SETUP.md`). Keyless sandbox check **passed**
(`reports/testnet/testnet_public.json`: endpoints `testnet.binance.vision`, reachable). The checker now isolates each
of its 11 checks, always cleans up and always writes results, and includes 3 journal-reconciliation checks. The live
preflight now **requires** a complete passing testnet run.

## 5. 24/7 operation

| item | status |
|---|---|
| restart policies, heartbeat healthchecks on all 9 running services | in place; all containers `healthy` |
| outage detection and logging | automatic on scheduler restart (`reports/ops/OUTAGES.md`, `outages.json`); 1 outage recorded (7 h 51 m, 2026-12-04) |
| missed-job catch-up, data backfill after outages | in place |
| DB integrity checks | daily; 14 SQLite DBs `ok` |
| resource and disk monitoring | `make daily` shows CPU and memory per container (about 3.2 GB of 8.3 GB in use); disk alert under 10% free (93% free) |
| host watchdog (alerts while Docker is down; restarts unhealthy containers) | implemented, **not installed** (`make watchdog-install`; your decision) |
| **macOS sleep** | **risk:** `pmset` shows `sleep 1`. The Mac stays awake only while some process prevents sleep. Fix: `sudo pmset -c sleep 0` (docs/ALWAYS_ON_DEPLOYMENT.md) |
| Linux/VPS migration guide | `docs/ALWAYS_ON_DEPLOYMENT.md` section 3 (no hosting purchased) |

## 6. Backups and recovery (`docs/BACKUP_AND_RECOVERY.md`)

All 7 accounts are backed up daily, each snapshot verified immediately, integrity-checked daily and restore-tested
weekly in a temporary directory. **Latest: all verified; restore test PASS.** `make backup-export` creates an encrypted
off-device archive (AES-256-GCM, scrypt; round trip and wrong-passphrase rejection tested). It is never uploaded
automatically.

## 7. Telegram (`docs/TELEGRAM_SETUP.md`)

Implemented, **not configured** (`make telegram-test`: not configured). It is outbound only: `sendMessage`, with no
commands, polling or webhooks. Freqtrade's interactive bot stays disabled. Alerts cover simulated trades opened and
closed, daily and weekly summaries, stopped workers, outages, data-sync failures, reconciliation failures, unexpected
balances, risk limits, kill switches, backup failures and checkpoints.

## 8. Dashboard

The Experiments page shows one card per account: name and version, starting capital, total / available / reserved
equity, net P&L, trades, win rate, PF, max drawdown, days, coverage, downtime, next checkpoint, and validation status
with a SIMULATED label. Unavailable metrics show their reason. Seven evidence categories are used: historical
research, locked holdout, experimental shadow, experimental paper, approved paper, exchange testnet and real money.
The table-wrap bug is fixed. 106 frontend tests pass.

## 9. Audits (read-only; nothing re-run or tuned)

* **Holdout** (`reports/HOLDOUT_INTEGRITY.md`): rule-based families are **sealed for performance but
  information-exposed**; ML forecasting is **partially contaminated** (the AI shadow trained on 2026-09-05..2026-12-04).
  Prospective data after 2026-12-04 must be the confirmatory evidence.
* **Evidence** (`reports/V4_EVIDENCE_AUDIT.md`):
  * Holm family vs DSR trials (77 hypotheses vs 301 configurations);
  * **defect: Holm applied m = 61, not the registered 77** (PROTOCOL_CHANGES #11; BO_V3@4h 0.0305 → 0.0385; no status
    change);
  * PORT_V3's 1.39 ratio comes from different trade selection, not per-trade differences;
  * material execution differences for 5 of 6 V3 candidates (BO_V3@4h: none);
  * the one-sided parity gate is too lenient (recommendation for a future protocol only);
  * the top 5 trades carry 54% of BO_V3@4h's net;
  * corrected p = 0.030 alone does **not** establish profitability.

## 10. Defects found and fixed in V4

1. AI-shadow signal audit crashed on NaN `enter_long`, losing 26 audit rows. Fixed and regression-tested. It was found
   by the new daily log scan.
2. A Telegram token embedded in a `/bot<token>/` URL escaped the redaction pattern (`requests` errors include that URL).
   Fixed and tested.
3. The new experiment's state directory was missing (crash-loop). Fixed in the builder.
4. `make backup` backed up only the paper account (a global `MODE` variable). Fixed: all accounts.
5. `make experiments-verify` ran under the system Python without numpy, so it never worked. Fixed (container).
6. The V3 forward evaluation plan was underpowered and had two uncorrected tests per account. Replaced before any
   forward trade (PROTOCOL_CHANGES #9).
7. The Holm family-size defect (logged, results preserved; PROTOCOL_CHANGES #11).
8. Daily jobs were skipped when the host slept through their hour. They now catch up.

## 11. Verification (this session)

| check | result |
|---|---|
| Python tests | **946 passed, 0 failed** (local .venv and Docker) |
| frontend | **106 passed**; production build OK |
| lint / compose | ruff clean; `docker compose config` OK |
| security scan | PASS, 0 secret findings |
| experiment configs frozen | `make experiments-verify`: OK; the 4 V3 accounts are byte-identical to commit 41dab24 |
| no historical optimisation | research code, configs, results and the experiment log are unchanged since V3 (git diff empty) |
| holdout sealed | no holdout access log; no holdout result; audit confirms no evaluation on 2025-06-01..2026-12-04 |
| live blocked | `make live-check` fails closed (no `config.live.json`); no live container, state DB or exchange keys; gate NOT ELIGIBLE |
| real-money trades | none: there is no live database and no exchange key exists in the environment |

## 12. What only the owner can do

See the final response in this session and `docs/INDEPENDENT_REVIEW.md` section 5. In short:
1. Fix the Mac sleep setting.
2. Optionally install the watchdog and set up Telegram.
3. Create testnet keys and run `make testnet-check`.
4. Make a weekly encrypted export.
5. Later: compliance verification, an independent review, and an always-on host.
