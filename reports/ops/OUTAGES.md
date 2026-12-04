# Outage log (paper/experimental bots)

Recorded from bot heartbeats and logs. Downtime is never hidden or backfilled.

| Start (UTC) | End (UTC) | Duration | Affected | Cause | Evidence |
|---|---|---|---|---|---|
| 2026-12-04 11:04:14 | 2026-12-04 18:55 (Docker restarted by agent) | ~7 h 51 m | tradebot, tradebot-ai-shadow, tradebot-scheduler, tradebot-api | Docker daemon stopped on the host (SIGINT to all containers; Docker Desktop quit or the computer slept/shut down) | `user_data/logs/paper/freqtrade.log`: "SIGINT received, aborting" at 11:04:14; last risk heartbeat 11:04:11; containers auto-restarted (`restart: unless-stopped`) when the daemon came back |
