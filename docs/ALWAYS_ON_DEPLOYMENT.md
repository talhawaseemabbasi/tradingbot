# Keeping TradeMind online 24/7

The forward experiments are only worth anything if the bots run continuously. Every gap is recorded as downtime and
weakens the evidence. This guide covers (1) what is already automatic, (2) the macOS settings this Mac needs, and
(3) how to move to an always-on Linux machine or VPS. **No hosting is purchased or created by this project, and no
host, free or paid, guarantees uninterrupted operation.**

## 1. What is already automatic

| mechanism | what it does |
|---|---|
| `restart: unless-stopped` (all services) | Docker restarts a container whose process exits or crashes, and restarts all of them when Docker starts |
| heartbeat healthchecks (all bots, scheduler, API) | a container is marked **unhealthy** when its bot loop stops writing heartbeats (more than 10 min) |
| scheduler watchdog (every 1–5 min) | alerts on stale heartbeats, halts, kill switches, config changes |
| outage detection | when the stack comes back after a gap of more than 10 min, the gap is appended to `reports/ops/OUTAGES.md` (+ `outages.json`) and an alert is sent |
| missed-job catch-up | daily backups, summaries and integrity checks missed while the host was asleep run on the next start |
| data-sync backfill | after a long outage the hourly sync downloads from the last stored candle, so no gap remains |
| restart reconciliation | each bot reconciles its DB (and, live, the exchange and order journal) before any new entry |
| integrity, backups, restore test | daily `PRAGMA quick_check`, verified backups, weekly restore test |
| **host watchdog** (optional, you install it) | runs on the host every 5 min: alerts when **Docker itself** is down (the in-container scheduler can't), and restarts a `tradebot` container that stays unhealthy or exited (at most 3 times in 6 h; never other projects; never the live profile; never after `make stop`) |

Install the watchdog: `make watchdog-install` (macOS LaunchAgent). Dry run: `make watchdog-check`.
Remove: `make watchdog-uninstall`. Log: `user_data/logs/host_watchdog.log`.

## 2. macOS: settings this Mac needs (re-measured 2026-12-04 21:27 UTC, V6)

**Recorded original settings** (`pmset -g custom`):
* AC power: `sleep 1`, `displaysleep 20`, `disksleep 10`, `womp 1`, `standby 1`, `powernap 1`.
* Battery: `sleep 1`, `displaysleep 0`, `disksleep 10`, `womp 0`.
* Power source: **battery, 57%, discharging**.
* Docker Desktop `AutoStart: false`.
* Host watchdog: not installed.

Change only the AC profile: `sudo pmset -c sleep 0 disksleep 0`. **Undo:** `sudo pmset -c sleep 1 disksleep 10`.

### Limits of running on a laptop

* A closed lid, an empty battery, a macOS update reboot, Wi-Fi loss or a crash stops everything. The watchdog runs on
  the same Mac, so it **cannot report a total host failure**. Only an outside signal can: e.g. noticing that the
  daily Telegram summary did not arrive.
* After a reboot, Docker Desktop starts only after you log in.
* For a real-money future, exchange-side stop-loss orders (`stoploss_on_exchange: true` in the live config) keep
  protecting open positions while the Mac is offline. TradeMind's time-limit and signal exits do **not** run while
  it is offline.

### Previous measurement


`pmset -g` on this Mac shows **`sleep 1`**: the system sleeps after 1 minute idle, and sleep is currently held off
only because some process is preventing it. If that process stops, the Mac sleeps and **every bot stops**. A
sleeping or shut-down Mac is the most likely cause of the 7 h 51 m outage on 2026-12-04.

Do this once (needs your password; plugged into power):

```bash
sudo pmset -c sleep 0 disksleep 0      # never sleep on the charger (display may still turn off)
sudo pmset -c womp 1                   # wake for network access
sudo pmset -a autorestart 1            # restart after a power failure (where the hardware supports it)
pmset -g                               # verify: sleep 0
```
Equivalent UI: System Settings → Battery (or Energy) → Options → "Prevent automatic sleeping on power adapter when
the display is off" → on.

Also:
* **Docker Desktop** → Settings → General → "Start Docker Desktop when you sign in" → on. Resources: keep 8 GB RAM or
  more (current use is about 3.2 GB; the AI shadow can spike during its daily retrain).
* **MacBook lid:** closing the lid sleeps the Mac unless an external display, keyboard and power are connected. Keep
  it open, or don't rely on clamshell mode.
* **Reboots:** after a reboot, Docker Desktop starts only after you log in. With FileVault on, macOS can't log in
  automatically, so a reboot means downtime until you log in. Set macOS updates to download automatically but
  install manually (System Settings → General → Software Update → Automatic Updates) and install them at a time you
  choose.
* **Wi-Fi drops** pause data and alerts; prefer Ethernet if available.
* A temporary alternative while a terminal is open: `caffeinate -dimsu`. It stops when the terminal closes.

Even with all of this, a laptop is not a server. Every outage is recorded, never hidden.

## 3. Moving to an always-on Linux machine or VPS (when you decide to)

Sizing for the current stack (main paper bot, AI shadow, 5 experiment bots, scheduler, API): **4 vCPU, 8 GB RAM
(16 GB comfortable), 40 GB SSD**, Ubuntu 24.04 LTS or Debian 12. A spare always-on home machine works too. Any provider
costs money and has its own maintenance windows; compare SLAs yourself.

**Important for the experiments:** never run the stack on two machines at the same time. Two copies of the same
experiment account would diverge and break its evidence. Migrate with a short, recorded gap.

1. **Prepare the server (as root once):**
   ```bash
   adduser trademind && usermod -aG sudo trademind
   # SSH keys only: put your public key in ~trademind/.ssh/authorized_keys, then in /etc/ssh/sshd_config:
   #   PasswordAuthentication no ; PermitRootLogin no      -> systemctl restart ssh
   ufw default deny incoming && ufw allow OpenSSH && ufw enable     # do NOT open 8080/8081/8090
   timedatectl set-ntp true                                        # clock sync (Binance rejects skewed requests)
   apt install -y unattended-upgrades make git python3 && dpkg-reconfigure -plow unattended-upgrades
   ```
   Install Docker Engine + the compose plugin from Docker's official repository, then `usermod -aG docker trademind`.
2. **Code:** `git clone https://github.com/talhawaseemabbasi/tradingbot /opt/tradingbot`. The repository is public,
   so never commit secrets. Run `sudo chown -R trademind /opt/tradingbot`.
3. **Secrets:** copy `.env` over SSH from the Mac (`scp .env trademind@server:/opt/tradingbot/.env`), then
   `chmod 600 .env`. Never send it through chat or email.
4. **State (experiments continue, not restart):** on the Mac run `make backup`, then `make stop` (the gap starts here),
   then `make backup-export OUT=~/Desktop`. Copy the `.tmbk` file to the server with `scp`. On the server:
   ```bash
   mkdir -p user_data/exports && mv ~/trademind-backup-*.tmbk user_data/exports/   # inside the mounted user_data/
   docker compose run --rm --no-deps --entrypoint "" tradebot python scripts/backup_export.py \
     decrypt user_data/exports/trademind-backup-<ts>.tmbk --to user_data/restore     # asks for the passphrase
   # for each account in user_data/restore/snapshots/<account>/<ts>/:
   docker compose run --rm --no-deps --entrypoint "" tradebot python scripts/backup_cli.py restore <account> <snapshot dir>
   ```
   (`user_data/` is mounted into the container, so restore from there.) Copy `user_data/restore/files/reports/research_v3/forward_ledger.json` and `files/reports/research_v4/checkpoint_log.json` back into
   `reports/` (or use the versions committed in git, if they are newer).
5. **Build and start:** `make setup` (image), `make data`, copy `frontend/dist` from the Mac (or `make frontend` with
   Node), then `make paper`. Check with `make daily`.
6. **Record the migration** for each experiment:
   `python3 scripts/experiments.py event EXP_... note "migrated Mac -> server; gap <from>-<to>"`. The gap is counted
   as downtime automatically.
7. **Boot and watchdog:** copy `deploy/linux/trademind.service`, `trademind-watchdog.service` and
   `trademind-watchdog.timer` to `/etc/systemd/system/`, adjust the paths if not `/opt/tradingbot`, then
   `systemctl daemon-reload && systemctl enable --now trademind.service trademind-watchdog.timer`.
8. **Dashboard:** never expose ports. From your laptop: `ssh -L 8090:127.0.0.1:8090 trademind@server`, then open
   http://127.0.0.1:8090.
9. **Off-server backups:** `make backup-export` weekly and copy the file to your own machine (`scp`). The server's
   daily backups are on the same disk as the data.
10. Decommission the Mac stack only after `make daily` is green on the server: `make stop` on the Mac. Don't start it
    again unless the server is permanently off.
