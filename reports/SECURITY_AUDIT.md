# Security and source-code audit (self-review)

**This is an adversarial self-review plus automated scans. It is not an independent external audit.** An
independent review is a separate, still-open live requirement (#14).

Automated scan results: `reports/security_status.json` (`make security`).

## 1. Automated security checks (2026-12-04)
| Check | Result |
|---|---|
| Secret scan of all git-tracked files + `.env.example` | 0 findings (scanner tested on planted secrets) |
| Config hardening (dry-run default, 127.0.0.1 binding, no keys in configs, no Telegram commands, no force entry, secrets gitignored, compose ports) | 0 failures |
| `pip-audit` on `requirements.lock` (110 packages) | 0 known vulnerabilities |
| `npm audit` (dashboard) | 6 findings (3 moderate, 1 high, 2 critical), **all in dev-only build tooling** (Vite 5 / esbuild / vitest). `--omit=dev`: 0. The shipped static bundle has no runtime dependency except React. Fixing needs Vite ≥ 6 (major upgrade), so it's deferred and tracked. |
| API authentication | bearer token ≥ 24 chars, constant-time compare, all non-health endpoints 401 without a token (tested) |
| API write surface | none: POST/PUT/PATCH/DELETE → 404/405 on every route (tested) |
| API rate limit | 429 after the per-client limit (tested) |
| Redaction | env secrets, bearer tokens, `key=value` credentials, Telegram token shapes (tested) |
| Network exposure | every published port is `127.0.0.1:` (tested); live service only under profile `live`, `restart: "no"` |

## 2. Source-code audit: items requested by the owner
| Area | What was checked | Finding | Status |
|---|---|---|---|
| Prediction targets | V1 label `log(close[t+4]/open[t+1])`; V2 F1 label = net return from open[t+1] to open[t+1+h] (matches the time exit) | correct (unit tests) | OK |
| Candle alignment | Freqtrade backtest slicing (source read: last row = last *closed* candle); `merge_informative_pair`; V2 `causal_merge` | correct (tests at 15m/1h boundaries) | OK |
| Future-data leakage | perturb-future causality tests (V1 + V2 features, V2 strategy signals); FreqAI targets computed only before each training cutoff (source); in-window purge; V2 development data truncated at the holdout start; direct truncation test of the FreqAI pipeline | see `reports/analysis_results.json` and FINAL report §Leakage | see report |
| Model-cache contamination | FreqAI per-identifier caches; TradeMind incumbent cache | **Defect found and fixed**: the process-wide incumbent cache could hand a *later-trained* model to an earlier window when several backtests ran in one process (e.g. lookahead-analysis). Fix: the incumbent must have been fit before the candidate's evaluation window (`fit_end <= eval_start`). Research identifiers include a code hash; the lookahead tool purges caches. | fixed |
| Trade accounting | mark-to-market equity (tests); research simulator vs Freqtrade on the same config | 95% of entries matched, 96% same outcome sign, return correlation 0.76; Freqtrade's 15m stop checks give **lower** returns than the 1h research simulator (0.39% vs 0.54% per trade) | documented: research simulator is optimistic vs production |
| Unrealistic execution | stop-first intrabar rule, gap fills at the open, next-open entries, take-profit never better than target | **V1 defect found and fixed**: Freqtrade fills a gap-through-stop at the stop price unless the whole candle is below it. Fix: `stop_gap_exit` at the open | fixed |
| Transaction costs | each side charged once (test proves flat price → exactly 2 × cost); Freqtrade `--fee` applied both sides | paper (dry-run) fills use the live order book plus the exchange fee, but **no extra spread/slippage allowance**, so paper fills can be better than the research cost model | documented |
| Risk-control bypasses | force entry, Telegram/UI, +30% stake round-up, exceptions in callbacks (Freqtrade wrappers fail open), V2 approvals, analysis wrappers, shadow bots | every path rejected (tests); V2 approvals validated against the current gate report; wrappers refuse dry-run/live | OK |
| Duplicate orders | deterministic intent IDs, in-flight intents block re-entry, restart reconciliation, unknown exchange orders halt | tests pass. Limitation: Freqtrade 2026.11 offers no strategy hook for exchange `clientOrderId` | partially mitigated |
| Position sizing | risk / (stop + costs), caps, lot rounding down, minimum-notional skip | tests pass; small-account effects in STRESS_TEST_REPORT | OK |
| Stop-loss behaviour | initial 3% backstop → per-trade stop applied right after fill (`order_filled` runs before the after-fill stop adjustment — source verified) | V2 4h/1d strategies need stops > 3%, which the current risk config rejects; deploying one would need an owner-authorized limit change | documented |
| Restart recovery | persisted halts/HWM/day-start/kill switch, intent reconciliation, live exchange reconciliation | tests pass | OK |
| Data quality | duplicates, gaps, alignment, incomplete/stale candles, OHLC sanity, manifest with SHA-256 | **V1 defect found and fixed**: pandas 3 millisecond timestamps were mis-read as misaligned. 565 missing 15m candles (real exchange outages) are reported, not filled | fixed |

## 3. Other defects found and fixed during V2 (adversarial review)
* Non-reproducible missed-fill sampling (Python `hash()` salt) → stable CRC32.
* Timezone-aware datetime comparison failure in the random-entry benchmark → naive UTC datetime64.
* Backup snapshots of WAL databases were unreadable read-only → snapshots switched to rollback-journal mode.
* Secret-scanner regex matched across newlines (false positives) → same-line matching; tests added.
* Gate code: deflated-Sharpe dispersion inflated by 1–5-trade configurations; random benchmark missing for adaptive/meta candidates; un-evaluable checks counted as FAIL → corrected (PROTOCOL_CHANGES #7; the verdict is unchanged).
* V1: memory leak (exception tracebacks pinned training data in Freqtrade's log buffer); OOM in 8 GB Docker → fixed (behaviour equivalence verified, see FINAL report).

* **SQLite across the host/VM boundary (found during the live kill-switch drill):** `make kill` ran on the host and wrote
  to the risk database while the bot (inside the Docker VM) had it open in WAL mode. WAL shared-memory locking does not
  work across that boundary: the host connection checkpointed and removed the WAL files, after which the bot's writes
  went to an orphaned WAL (risk heartbeat frozen; API could not open the DB). Integrity check stayed `ok`; ~1 minute of
  heartbeat/decision writes was lost; the bot was restarted. Fixes: operator commands that touch the databases now run
  inside the running `tradebot` container (`make status/kill/unkill/paper-report`), the API mounts only the state
  directory writable (needed for SQLite's lock file; code is SELECT-only), regression test added, RUNBOOK warning.

## 3b. V3 findings (2026-12-04)

* **Fee-biased stop placement (HIGH, fixed in `be20688`).** `custom_stoploss` used `stoploss_from_open()`
  with Freqtrade's fee-inclusive `current_profit`, so every stop sat about 2 × fee (~30 bp) tighter than the distance the risk
  engine sized for. With a median 1.7% stop, that is about 17% tighter. The loss per stop-out was *not* larger than planned,
  but stops triggered more often, and the production results understated the researched strategy. It was found by the
  V3 trade-by-trade execution reconciliation. The fix uses `stoploss_from_absolute(open × (1 − stop))`. Regression tests cover four price/profit
  combinations and price already through the stop. Parity after the fix: 99.2% of entries matched, 0.0 bp stop
  difference (`reports/EXECUTION_PARITY_REPORT.md`).
* **New surfaces added in V3, and their controls:**
  * Four experiment containers (`tradebot-exp-*`). They expose no ports and no API server, run dry-run only, refuse to start live
    (process block, tested), mount config read-only, and each has its own state directory and kill switch.
    `make emergency-stop` also stops them.
  * `/api/v3/experiments`, `/api/v3/comparison`. These are read-only, require the bearer token and are redacted. Write methods
    return 405 (tested).
  * `scripts/testnet_check.py`. Keys are read only from the environment or the gitignored `.env.testnet`, the checker runs on
    the host (never mounted into containers), keys are never printed, and a sandbox guard refuses mainnet endpoints (tested).
  * Frozen experiment registries are hash-checked. The bot refuses edited entries, and the scheduler alerts on config changes.
* **Freqtrade order-path audit (pinned 2026.11).** `create_order` is not retried, which is good: no duplicates. But a
  timeout leaves the order outcome unknown, and no deterministic client order id is sent. TradeMind fails closed: after 30
  minutes the intent becomes `unresolved`, all entries are blocked, and live reconciliation halts on unknown orders or
  balances. A test pins this upstream behaviour (`docs/EXCHANGE_RELIABILITY.md`).
* **Operational:** a 7 h 51 min outage on 2026-12-04, caused by Docker Desktop stopping on the host, is recorded in
  `reports/ops/OUTAGES.md`. The containers restarted automatically when Docker came back.

## 4. Open risks
1. No independent external review (requirement #14).
2. No exchange testnet run and no live reconciliation against a real account (needs owner keys).
3. No deterministic exchange `clientOrderId` (Freqtrade sends none). Duplicate protection relies on intents and reconciliation;
   an ambiguous order timeout blocks entries until a human resolves it (safe, but needs attention).
7. Exchange stop orders are stop-*limit* (limit ratio 0.99). In a fast gap the stop may not fill; the bot-side
   `stop_gap_exit` market exit is the second layer, and it requires the bot to be running.
8. Single host: a Docker Desktop or host stop halts all bots (observed once, ~8 h). Exchange stop orders stay in place, but
   no new protective actions happen while the host is down.
4. Paper fills can be optimistic relative to the research cost model.
5. Dashboard dev-tooling vulnerabilities (not shipped).
6. A laptop deployment sleeps or loses network. Use an always-on host before any live pilot.

## V4 findings (2026-12-04)

* **Fixed:** Telegram bot tokens embedded in `https://api.telegram.org/bot<token>/...` URLs (as printed by `requests`
  connection errors) did not match the token redaction pattern, because of a word-boundary issue. Env-value
  redaction already covered the configured token, so this was defence in depth. Pattern fixed; test
  `test_telegram_token_is_redacted_even_inside_the_bot_url`.
* Notifications are verified outbound-only: `sendMessage` only, no polling, webhooks or commands; Freqtrade's
  interactive Telegram stays disabled (test).
* Encrypted off-device backups: AES-256-GCM with a scrypt-derived key; the passphrase is never stored; `.env` excluded
  by default; `user_data/exports/`, `user_data/restore/` and `*.tmbk` are gitignored. Nothing is uploaded automatically.
* Host watchdog: touches only `tradebot` compose-project containers, never the live profile; reads the Telegram token
  from `.env` locally and sends only `sendMessage`.
* The live preflight now also requires a complete, passing testnet run (`live_guard.REQUIRED_TESTNET_CHECKS`).
* The repository is **public** on GitHub. Full-history secret scan before the first push: clean. Keep `.env*` out of git.
