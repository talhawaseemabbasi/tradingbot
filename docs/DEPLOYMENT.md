# Deployment

## Local machine (no hosting subscription)
`make paper` on your own computer works. The containers restart automatically after a Docker or computer restart
(`restart: unless-stopped`) and reconcile before any entry. Limits:
* **Sleep, power and network**: while the computer sleeps or is offline, the bot does not run. Exchange-side
  stops (live) still work, but take-profit, time-limit and gap exits do not. Disable sleep (macOS: System Settings
  → Battery → prevent sleep when plugged in), keep the machine on mains power, and prefer wired network.
* Docker Desktop must start at login (Settings → General → Start Docker Desktop when you log in).
* Expect occasional gaps. They appear as heartbeat gaps and outages in `make paper-report`.

## Reliable hosting (paid; required before any live pilot)
A small always-on VPS (≥ 2 vCPU, 8 GB RAM, SSD) in a region allowed by your exchange. This costs money; no free
service guarantees uninterrupted operation.
1. Install Docker Engine + Compose v2. Create a non-root user and enable a firewall that allows SSH only.
2. `git clone`, then `make setup data test paper`. Copy no secrets over chat. Create `.env.live` on the server
   only when going live.
3. Keep every port on 127.0.0.1. View the dashboard through `ssh -L 8090:127.0.0.1:8090 user@host`.
4. Back up `user_data/backups/` off the server (e.g. `rsync` to your computer daily).
5. Set the exchange API key's IP restriction to the server's static IP.

## Migration
`make stop` → `make backup` → copy `user_data/backups/<mode>/<ts>` and `config/approved_strategies.json` to the
new host → `make restore BACKUP=…` → `make paper`. Keep paper and live state directories separate.

## Resource limits
Compose caps memory and CPU per container: tradebot 2 GB/2 CPU, ai-shadow 3 GB/2 CPU, scheduler 1.5 GB/1 CPU,
api 512 MB/0.5 CPU. Logs rotate (20 MB × 5 per container).
