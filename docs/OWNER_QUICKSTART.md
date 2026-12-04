# Owner quickstart: what YOU need to do

Everything else runs automatically. Nothing here trades real money: live trading is locked and stays locked until all
20 requirements pass **and** you explicitly authorize it.

## Where things stand (2026-12-04)

* **Binance spot testnet:** done. You set up the keys, and all 11 checks passed after the V6 fixes. Nothing more to do.
* **Strategy evidence:** no strategy has shown a usable edge. The best one (BO_V3@4h) was re-tested on 8 other
  coins: **INCONCLUSIVE** (positive on average, but not statistically reliable, carried by a few big trades, and its
  realistic portfolio hit the 10% loss limit). See `reports/CROSS_MARKET_VALIDATION.md`.
* **5 experiment accounts:** running on simulated money, collecting evidence. Expect very few trades.

## 1. Today: keep the Mac running (most important; about 10 minutes)

Measured 2026-12-04 21:27 UTC: the Mac was **on battery (57%, about 5 h 40 min left)**. On power it is set to sleep
**about 20 minutes after your last activity**. Battery empty or sleep = every bot stops.

1. **Plug the Mac into power** and keep the **lid open**.
2. Terminal (asks for your Mac password):
   ```bash
   sudo pmset -c sleep 0 disksleep 0     # on charger only: never sleep (the screen may still turn off)
   pmset -g custom                       # check: under "AC Power" -> sleep 0, disksleep 0
   ```
   **Undo** (your original values, recorded 2026-12-04): `sudo pmset -c sleep 1 disksleep 10`.
   Battery behaviour is not changed.
3. **Docker Desktop** → Settings → General → tick **"Start Docker Desktop when you sign in"** (it is currently **off**).
4. **Watchdog** (alerts and auto-restarts if a bot or Docker stalls):
   ```bash
   cd ~/dev/tradingbot && make watchdog-install
   ```
   Remove any time: `make watchdog-uninstall`. If the whole Mac is off, nothing on it can alert you; only Telegram
   *silence* will tell you (see "Limits" in `docs/ALWAYS_ON_DEPLOYMENT.md`).

## 2. Today: Telegram (about 5 minutes)

Follow `docs/TELEGRAM_SETUP.md`. In short: create a bot with @BotFather → send it "hi" → `make telegram-setup` (hidden
prompt, never paste the token anywhere else) → `docker compose up -d --force-recreate tradebot tradebot-scheduler` →
`make telegram-test`.

## 3. Weekly: an off-computer backup (2 minutes)

```bash
cd ~/dev/tradingbot
make backup && make backup-export OUT=/Volumes/<your USB drive>
```
Choose a passphrase (12+ characters) and keep it in your password manager. Without it, the backup can't be opened.

## 4. Daily: one command (1 minute)

```bash
cd ~/dev/tradingbot && make daily
```
It answers:
* is everything running (containers, heartbeats)?
* are the 5 experiments healthy, and did they trade (closed/open counts, equity)?
* is data current? are backups current and verified?
* was there any error or risk limit?
* is live trading still locked?

The last line `all checks OK` means nothing to do; otherwise read the `[ATTN]` lines (`docs/RUNBOOK.md` explains each).
`make experiments` shows just the account table.

## Emergency commands: what happens to positions

| command | new trades | open (simulated) positions | protective stop orders |
|---|---|---|---|
| `make kill` | blocked (stays blocked after restarts) | still managed: stops and exits keep working | untouched |
| `make stop` | none (bots stopped) | **not managed** while stopped, and **not sold**. They resume on `make paper` | stay on the exchange (live only; none today) |
| `make emergency-stop` | blocked, then all trading bots stopped | **not managed, not sold**. Nothing is ever liquidated automatically | stay on the exchange (live only) |

Resume: `make paper` (and `make unkill` after you've checked why you stopped).

## What to expect

* Few trades: about 1–6 a month per account. Weeks with none are normal, and so are early losses.
* Day 90 (2027-03-04) is an operational review, **not** proof of profitability.
* **Honest outlook:** with the evidence so far, real-money trading is not justified, and more strategy research is
  not recommended (see `reports/LIVE_READINESS_REPORT.md`, V6). The experiments can keep running cheaply as passive
  monitoring.

## Only if a strategy ever qualifies (not now)

Pakistan regulatory check (current PVARA status from the regulator itself; a Binance testnet account proves nothing
about real-account eligibility or licensing), an independent qualified review, an always-on machine
(`docs/ALWAYS_ON_DEPLOYMENT.md`), and trade-only exchange keys with withdrawals disabled and IP restriction. You will
never be asked to paste keys into a chat.
