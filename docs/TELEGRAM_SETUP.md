# Telegram alerts (optional, outbound-only)

**Status: implemented, not configured.** `make telegram-test` currently reports `telegram configured: no`. Alerts
also go to the container logs, so nothing is lost without Telegram. You just won't be notified.

**Quick version:** in Telegram, talk to @BotFather → `/newbot` → copy the token → send your bot "hi" → open
`https://api.telegram.org/bot<TOKEN>/getUpdates` in your browser to read your chat id → put both into `.env` →
`docker compose up -d --force-recreate tradebot tradebot-scheduler` → `make telegram-test`. Details in "Setup" below.

## What you will receive

Every message starts with a label that tells you what kind of money is involved:

| label | meaning |
|---|---|
| `[PAPER - SIMULATED, no real money]` | paper bot, experiment accounts, scheduler. **All current messages.** |
| `[LIVE - REAL MONEY]` | only ever after a future, explicitly authorized live start (none exists) |
| `[HOST WATCHDOG - operational alert, no trading]` | Docker or the host itself |

After the label, `ACTION REQUIRED` means you need to do something (a reconciliation problem, unexpected balance, failed
backup, a stopped bot, low disk, database problem); `RISK WARNING` means a risk limit or halt fired. Experiment trade
messages also say **SIMULATED - experimental paper, not real money**.

| event | sent by | when |
|---|---|---|
| experimental paper trade **opened** / **closed** with simulated P&L | scheduler (every 5 min) | each new trade in any experiment account |
| daily experiment summary / **weekly strategy comparison** | scheduler | 00:08 UTC daily / Mondays 00:09 UTC (descriptive only) |
| daily / weekly / monthly paper summary | scheduler | 00:05 UTC |
| worker stopped (stale heartbeat), experiment halted / **risk limit reached** / **kill switch** | scheduler | within 5 min |
| **Docker outage** (live alert while down) | host watchdog (if installed) | within 5 min |
| outage recovered (with duration) | scheduler | on restart after any gap over 10 min |
| data synchronization failed / data stale / low disk | scheduler | hourly checks |
| **order reconciliation failed**, **unexpected account balance** | live bot (order journal) / scheduler (experiment equity cross-check) | as detected |
| **backup failed** / restore test failed / database integrity failed | scheduler | daily / weekly |
| **evaluation checkpoint reached** (90 days, trade-count looks) | scheduler | when reached |
| main paper bot: entry/exit filled, risk events, kill switch | paper bot | as they happen |

## Security properties

* **Outbound only.** TradeMind calls only Telegram's `sendMessage`. It never polls for updates and registers no
  commands or webhooks, so a Telegram message cannot control the bot, place or cancel orders, or change settings.
  Freqtrade's own interactive Telegram bot stays **disabled** in every shipped config. Both are pinned by
  `tests/test_v4_ops.py::test_notifier_is_outbound_only`.
* Messages pass through the redaction filter (keys, tokens and secrets are masked) and never include credentials.
* The bot token is a secret: it lives only in `.env` (gitignored), never in code, logs or chat.

## Setup (about 5 minutes, done by you)

1. In Telegram, open **@BotFather** → `/newbot` → choose a name and a username ending in `bot`. BotFather replies with
   a **token**. Keep it private.
2. Open a chat with your new bot and send it any message (e.g. "hi"). Bots can only message people who wrote first.
3. Find your **chat id**. In your own browser (not in a chat with anyone), open
   `https://api.telegram.org/bot<TOKEN>/getUpdates` and read `"chat":{"id": 123456789, ...}`. That number is the
   chat id. Don't share a screenshot of this page: the URL contains the token.
4. Add both to `.env` in the repository root with a text editor (not `echo`, which lands in shell history):
   ```
   TRADEMIND_TELEGRAM_BOT_TOKEN=<token from BotFather>
   TRADEMIND_TELEGRAM_CHAT_ID=<chat id>
   ```
5. Containers read `.env` only when they are created, so recreate the two that send alerts:
   ```bash
   docker compose up -d --force-recreate tradebot tradebot-scheduler
   ```
   This restarts the paper bot and the scheduler (about a minute; the downtime is recorded). Experiment bots don't
   send Telegram messages themselves, so they don't need recreating.
6. Test: `make telegram-test` → `telegram configured: yes; delivered: yes (HTTP 200)` and a message in your chat.
7. Optional, for alerts while Docker itself is down: `make watchdog-install` (see `docs/ALWAYS_ON_DEPLOYMENT.md`).
   It reads the same two values from `.env` on the host.

To stop alerts, remove the two lines from `.env` and recreate the containers as in step 5. If the token ever
leaks, revoke it in @BotFather (`/revoke`) and repeat steps 4 to 6.
