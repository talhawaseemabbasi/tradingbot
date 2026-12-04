# Telegram alerts: setup (about 5 minutes)

**Status: implemented, NOT configured** (`make telegram-test` says `telegram configured: no`). It counts as verified
only after you complete the steps below and the test message actually arrives.

## Steps (on your Mac)

1. **Create the bot.** In the Telegram app, open **@BotFather** (the official one, with the blue check mark), send
   `/newbot`, and choose a display name and a username ending in `bot`. BotFather replies with a **token** like
   `123456789:AA…`. Treat it like a password.
2. **Say hi to your bot.** Tap the link BotFather gives you (t.me/<your_bot>), press **Start**, and send `hi`. A bot can
   only message people who wrote to it first.
3. **Run the secure setup** in Terminal:
   ```bash
   cd ~/dev/tradingbot
   make telegram-setup
   ```
   * Paste the token when asked. The prompt is **hidden**: nothing appears on screen, nothing goes into your shell
     history, and the token is never printed or logged.
   * The tool checks the token with Telegram, finds your chat id from your "hi" message, and asks
     `Save token and chat id to .env? [y/N]`. Type `y`.
   * It writes `TRADEMIND_TELEGRAM_BOT_TOKEN` and `TRADEMIND_TELEGRAM_CHAT_ID` into `.env` (permissions 600; `.env`
     is never committed). Every other line in `.env` is kept.
   * **Do not** open `https://api.telegram.org/bot<token>/...` in a browser: the token would stay in browser history.
4. **Load the settings** (the bots read `.env` only when their containers are created):
   ```bash
   docker compose up -d --force-recreate tradebot tradebot-scheduler
   ```
   This restarts the main paper bot and the scheduler (about a minute; the downtime is logged). The experiment bots
   don't send Telegram messages themselves, so they are not restarted.
5. **Test:**
   ```bash
   make telegram-test
   ```
   Expected: `telegram configured: yes; delivered: yes (HTTP 200)`, and a message in Telegram that starts with
   `[PAPER - SIMULATED, no real money]`.
6. Optional: `make watchdog-install` also uses these two values to warn you if **Docker itself** stops (see
   `docs/ALWAYS_ON_DEPLOYMENT.md`).

If it fails:
* **`HTTP 401`:** the token is wrong or revoked.
* **"No private message found":** send your bot `hi`, then run step 3 again.
* **`configured: no` after step 4:** run step 4 again.

If a token ever leaks, send `/revoke` to @BotFather and repeat steps 3–5.

## What you will receive

| label at the start of every message | meaning |
|---|---|
| `[PAPER - SIMULATED, no real money]` | everything today: paper bot, 5 experiment accounts, scheduler |
| `[LIVE - REAL MONEY]` | only after a future, explicitly authorized live start (none exists) |
| `[HOST WATCHDOG - operational alert, no trading]` | Docker or the Mac itself (only if the watchdog is installed) |

`ACTION REQUIRED` = you need to do something. `RISK WARNING` = a risk limit, halt or kill switch fired.

| event | when |
|---|---|
| experimental paper trade **opened** / **closed**, with simulated P&L (marked SIMULATED) | within 5 min |
| daily experiment summary · **weekly strategy comparison** · **monthly experiment summary** | 00:08 UTC daily · Mondays 00:09 · 1st of month 00:10 |
| daily / weekly / monthly paper-account summary | 00:05 UTC |
| worker stopped (stale heartbeat) | within 1–5 min |
| **kill switch** engaged or released; **risk limit reached** (new halt) on any account | within 1 min |
| Docker / host outage (live alert, watchdog only); outage recovered with duration (scheduler) | 5 min / on restart |
| data synchronisation failed · data stale · low disk | hourly |
| order reconciliation failed · unexpected balance · manual intervention needed | as detected |
| backup failed · restore test failed · database integrity failed | daily / weekly |
| evaluation checkpoint reached | when reached |

## Security

* **Outbound only.** The running system calls only `sendMessage`: no commands, no polling, no webhooks, and
  Freqtrade's interactive Telegram bot stays disabled. A Telegram message cannot trade, cancel or change anything.
  `make telegram-setup` reads your updates once, locally, only to find your chat id.
* Messages pass through redaction (keys and tokens are masked, including tokens inside Telegram URLs). Tokens never
  appear in source code, logs or reports.
