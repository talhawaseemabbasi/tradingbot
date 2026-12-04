# Emergency runbook

Principles: **stop new risk first, never blind-liquidate on an error, reconcile before resuming, and
have a human review every critical event.** All commands are local. The dashboard and notifications are
read-only on purpose.

> **Never open the state databases (`user_data/state/*/*.sqlite`) from the host while the containers run** (sqlite3
> CLI, DB browsers, host Python). SQLite WAL locking does not work across the host↔Docker-VM boundary and can lose
> writes or corrupt the database. The Make targets run such commands inside the `tradebot` container automatically.

## 0. Universal first step: block new entries

```bash
make kill REASON="describe what you saw"        # persistent; survives restarts
make status                                     # confirm: kill switch ENGAGED
```
This blocks entries at the risk gate and cancels still-open entry orders on the next check. Existing
positions keep their stop and exit management. To also stop the bot process: `make emergency-stop`.
That does **not** close positions. In live mode, exchange-side stop orders (if placed) remain on the exchange.

Disengaging needs human review: `make unkill` (interactive; asks what was reviewed).

### The three levels: what each does to open positions

| action | command | new entries | bot processes | existing positions | exchange-side stops (live) |
|---|---|---|---|---|---|
| **Block new entries** | `make kill REASON=...` | blocked (persistent, survives restarts); still-open entry orders are cancelled | keep running | **fully managed**: stops, take-profits, time limits and exits keep working | stay on the exchange |
| **Graceful stop** | `make stop` | none (nothing runs) | all paper services and experiment bots stopped; an operator-stop marker tells the host watchdog not to restart them | **not managed while stopped**: no exit signals, no time limits. Nothing is liquidated. Paper/experiment positions resume management on `make paper` | stay on the exchange and keep protecting the position |
| **Emergency shutdown** | `make emergency-stop` | blocked first (kill switch), then every trading process stops, including a live bot if one runs | stopped (API/scheduler keep running for visibility) | **not managed and not closed**. Nothing is sold automatically: selling on an error can be worse than holding | stay on the exchange; check them on the exchange UI |

To close a live position during an emergency, do it deliberately on the exchange UI (or restart with the kill switch
engaged so TradeMind's exits run without new entries), then reconcile (section 3). Resume paper operation with
`make paper` (which also removes the operator-stop marker) and `make unkill` after review.

## 1. Exchange API outage or errors

Symptoms: `api_unhealthy` in decisions, Freqtrade log errors, a stale heartbeat.
1. Entries are already blocked by the gate. Engage the kill switch if the outage lasts more than a few minutes.
2. Check the exchange status page. Do not restart repeatedly: the container restart policy is bounded (`on-failure:3`).
3. Live: log in to the exchange UI and verify open orders, fills and balances by hand.
4. After recovery: restart (`make paper` / live re-activation). Startup reconciliation must pass before
   any entry (`make status` shows `reconciled at`).

## 2. Stale data feed

Symptoms: `stale_data:*` reasons and old `last_candle` values in the heartbeat. Entries are blocked automatically.
Check network, clock sync (`date -u`) and the exchange. Do not lower `max_candle_delay_seconds` to "fix" it.

## 3. Unresolved / unknown orders (`order_ambiguous`, `order_orphan_fill`, `unresolved_intents`, `order_state_unknown`)

Live orders carry a TradeMind client id (`tm-...`) recorded in a write-ahead journal **before** they are sent. Most
uncertainty resolves automatically within about 2 minutes: the exchange is asked by client id, never by resending.
Orders that never arrived are marked `not_placed`; orphan **open** orders are cancelled. Details:
`reports/EXECUTION_RELIABILITY.md`. A human is needed when an alert says `orphan_fill`, `orphan_open`,
`inconsistent` or `unresolved` (lookups failing for 30+ minutes):

1. Kill switch on (`make kill`). Entries are already blocked by the journal; this makes it explicit and persistent.
2. List what is uncertain: `docker compose exec tradebot python scripts/tm.py --mode live orders`
   (shows client id, exchange id, filled amount, state).
3. On the exchange UI or API, find the order **by its client id** and check fills and balances.
   * Filled entry that Freqtrade doesn't track: sell it deliberately on the exchange, or keep it and accept that
     TradeMind won't manage it (then see section 5). Don't leave it unprotected without deciding.
   * Open order still resting: cancel it on the exchange.
4. Record what you verified and resolve it (interactive; needs a note and a typed confirmation):
   `docker compose exec tradebot python scripts/tm.py --mode live resolve-order <client id>`;
   for intents: `... scripts/tm.py --mode live resolve-intent <id>`.
5. Restart so reconciliation runs again, then `make unkill` after review.

## 4. Failed or missing protective stop

Stops can fail, be rejected, or fill far worse than planned (gaps, thin books). Freqtrade re-places
stop-on-exchange orders on its interval. TradeMind's `stop_gap_exit` also market-exits if price is
already through the stop.
1. Kill switch on.
2. Live: confirm on the exchange whether a stop order exists for each open position.
3. If not, place a protective stop manually in the exchange UI, or close the position manually if you
   judge that safer. That is a human decision, not an automated liquidation.
4. Record what happened in the incident log before resuming.

## 5. Unexpected position or balance mismatch (`unexpected_position`, `missing_position`)

Live reconciliation raises a critical `reconciliation` halt. Causes include manual trades on the same
account, partial fills during an outage, or deposits and withdrawals. Use a dedicated subaccount to avoid
this. Reconcile by hand, then `make risk-reset KIND=reconciliation` (interactive) and restart.

## 6. Risk halts

* `daily_loss`: clears automatically at the next UTC day unless configured to require human reset.
* `max_drawdown`, `live_loss_tolerance`, `reconciliation`: require `make risk-reset KIND=<kind>` after review.
  Clearing `max_drawdown` re-bases the high-water mark to current equity.
* Do not raise limits to get back into the market. Limits are never changed automatically.

## 7. Corrupted state

* Risk state: `user_data/state/<mode>/risk_state.sqlite`. Freqtrade trades: `tradesv3.<mode>.sqlite`.
* A corrupt kill-switch file counts as **engaged**. A corrupt model-promotion state counts as **nothing approved**.
* Restore from backup (below) with the bot stopped. If you can't restore, keep the kill switch engaged,
  reconcile positions by hand on the exchange, and start with fresh state only after review.

## 8. Manual exchange access (live)

Keep exchange login (with 2FA) available independently of this machine. You can always cancel orders and
close positions in the exchange UI. The bot reconciles on its next start and halts if anything doesn't match.

## 9. Forward experiment accounts (V3)
* Daily: `make daily` (all heartbeats, halts, data freshness, backups) and `make experiments` (status table).
* An experiment reported `stale`: run `docker compose logs --tail 100 tradebot-exp-<name>`, then `docker compose up -d tradebot-exp-<name>`.
  Downtime is measured automatically from equity-sample gaps. Also add host-level outages to `reports/ops/OUTAGES.md`.
* An experiment reported `halted` (for example, its 10% drawdown halt): this is a research outcome. Record it
  (`docker compose exec -T tradebot-scheduler python scripts/experiments.py event <ID> note "<what happened>"`) and do **not**
  reset it just to keep the experiment going without deciding, and writing down, why.
* Never edit `config/experiments/<ID>/*`: the bot refuses changed entries (frozen hash). To change an experiment, create a
  new version (`<ID>_v2`) with its own start time. Code fixes that affect experiments: restart the containers and
  record `scripts/experiments.py event <ID> code_update "<commit>: <reason>"` for each experiment.
* Experiment results never approve a strategy and never count toward the live requirements.

## Backups

Automatic: every account daily at 00:20 UTC, verified at 00:35, restore-tested weekly (Sunday 00:45). Manual:

```bash
make backup              # consistent, verified snapshot of every account (bots may keep running)
make backup-verify       # integrity check of the latest snapshots
make restore-test        # restore into a temporary directory and open the DBs (live state untouched)
make backup-export OUT=/Volumes/YourUSB   # encrypted off-device copy (asks for a passphrase)
```
Restoring and off-device procedures: `docs/BACKUP_AND_RECOVERY.md`. Never restore a paper state into the live
directory or the reverse.

## Infrastructure limits

Keeping the bot online: `docs/ALWAYS_ON_DEPLOYMENT.md` (macOS sleep settings, host watchdog, Linux/VPS migration).
Outages are detected and recorded automatically (`reports/ops/OUTAGES.md`) when the stack comes back.

A laptop sleeps, loses Wi-Fi and reboots for updates. When the host is asleep the bot is not running:
stops placed on the exchange still work, but TradeMind's time-limit and take-profit exits do not.
For continuous operation use an always-on machine or VPS (this costs money; nothing here is free
always-on hosting). Bind ports to localhost and use a VPN or SSH tunnel for remote viewing. Never expose
ports 8080, 8081 or 8090 publicly.
