# Owner quickstart: what YOU need to do

Plain-language checklist. Everything else runs automatically. Nothing here trades real money: live trading is locked
and stays locked until every one of the 20 requirements passes and you explicitly authorize it.

## Today (about 15 minutes)

### 1. Keep the Mac awake while plugged in (most important)

Measured on 2026-12-04, your Mac:
* was running on **battery** (63%, discharging);
* on power, it is set to **sleep about 20 minutes after your last activity** (`sleep 1`, `displaysleep 20`).

When it sleeps, every bot stops and the experiments record downtime.

1. **Plug the Mac into power** and keep the **lid open** (a closed MacBook lid sleeps the Mac).
2. Open **Terminal** and run (it asks for your Mac password):
   ```bash
   sudo pmset -c sleep 0          # on charger: never sleep (the screen can still turn off)
   sudo pmset -c disksleep 0      # on charger: keep the disk awake
   pmset -g custom                # check: under "AC Power" you should now see "sleep 0"
   ```
   **To undo** (back to how it was): `sudo pmset -c sleep 1 && sudo pmset -c disksleep 10`.
   These change only the "on charger" profile. On battery the Mac still sleeps normally, which protects the battery.
3. **Docker Desktop** → Settings (gear) → General → tick **"Start Docker Desktop when you sign in"**.
4. Check everything is fine: in Terminal, `cd ~/dev/tradingbot && make daily`. The last line should say
   `all checks OK`. For about a day after 2026-12-04 it will still list two already-fixed log errors.

### 2. Optional, recommended: the watchdog

```bash
cd ~/dev/tradingbot && make watchdog-install
```
Every 5 minutes it checks Docker and restarts a stuck bot. With Telegram set up, it messages you when Docker is down.
Remove it any time with `make watchdog-uninstall`.

### 3. Optional: Telegram alerts on your phone

Follow `docs/TELEGRAM_SETUP.md` (5 minutes). Every message says **SIMULATED, no real money** (or, only after a future
authorized live start, **REAL MONEY**). Messages that need you say **ACTION REQUIRED**.

## This week

### 4. Binance spot testnet (test money only)

Follow `docs/TESTNET_SETUP.md`. In short:
1. go to https://testnet.binance.vision and create a testnet API key;
2. put it in the file `.env.testnet` (never paste it into a chat);
3. run `make testnet-public`, then `make testnet-check`.

This proves the order-handling code against the real Binance test API. It is **not** a profit test.

### 5. An encrypted backup off this computer

Plug in a USB drive, then:
```bash
make backup && make backup-export OUT=/Volumes/<your USB drive name>
```
Choose a passphrase of 12+ characters and store it in your password manager: without it, the backup can't be opened.
Repeat weekly.

## Decisions only you can make (no rush)

| decision | what it means | where |
|---|---|---|
| Approve the **independent evidence proposal**? | a one-time, pre-registered test of BO_V3@4h on other coins. The fastest way to learn the edge is probably **not** real; it can't approve anything by itself | `reports/INDEPENDENT_EVIDENCE_PROPOSAL.md` |
| Approve **anytime-valid monitoring** (prospective-v5.0)? | a slightly faster, still statistically valid way to evaluate the 5 accounts. Only possible **before** they trade | `reports/PRACTICAL_VALIDATION_REVIEW.md` section 4 |
| Push the local commits to GitHub? | the repository is **public**; nothing is pushed without your OK | ask me |

## Every day (1 minute)

```bash
cd ~/dev/tradingbot && make daily
```
`all checks OK` = nothing to do. Otherwise read the `[ATTN]` lines. Most explain themselves, and
`docs/RUNBOOK.md` covers each one. Emergency: `make kill` blocks new entries (positions stay protected).

## What to expect

* The 5 experiment accounts trade rarely (about 1–6 times a month each). Expect weeks with no trades, and early losses
  are normal even for a good strategy.
* The first review date is **2027-03-04** (day 90). It is an operational check, not an approval.
* **Honest outlook:** no strategy is currently proven profitable, and forward evidence alone will take years. Real money
  stays locked. See `reports/PRACTICAL_VALIDATION_REVIEW.md`.

## Later, only if a strategy ever qualifies

Legal and compliance check for your country (Pakistan, PVARA), an independent qualified review, a dedicated always-on
machine (`docs/ALWAYS_ON_DEPLOYMENT.md`), and trade-only exchange API keys with withdrawals disabled and IP
restriction. You will never be asked to paste keys into a chat.
