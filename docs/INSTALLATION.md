# Installation

Paper trading needs no exchange account and no API keys.

## Requirements
* Docker Desktop (macOS/Windows) or Docker Engine + Compose v2 (Linux), with **≥ 8 GB RAM and 4+ CPUs** allocated to Docker.
* `git`, `make`, `python3` (any 3.9+ for the host helper scripts). Node ≥ 18 only to build the dashboard.
* About 2 GB of disk for data, models and logs.

## macOS / Linux
```bash
git clone <repo> tradingbot && cd tradingbot
make setup        # .env with random LOCAL credentials (mode 600) + build image tradebot:local
make data         # public OHLCV 2017-08 → latest closed candle (5m/15m/1h/4h/1d) + quality manifest
make test         # full test suite inside Docker (no network, no trading)
make frontend     # build the dashboard (needs Node)
make paper        # start tradebot, tradebot-ai-shadow, tradebot-scheduler, tradebot-api
make status       # risk / kill switch / heartbeat / last decisions
```
Open http://127.0.0.1:8090 and paste `TRADEMIND_API_TOKEN` from `.env`.

On Linux, if containers can't write to `user_data/` or `reports/`, run `sudo chown -R 1000:1000 user_data reports`
(the image runs as uid 1000).

## Windows
Use Docker Desktop with the **WSL2** backend. Clone and run everything from a WSL2 Ubuntu shell (`sudo apt install make
python3 git`). The commands are identical. Native Windows Python is not supported.

## Native Python (optional, macOS/Linux)
```bash
make setup-local                       # Python 3.12 .venv from requirements.lock (+ editable package)
make RUNTIME=local data test-local research report
make paper-local                       # foreground paper bot without Docker
```

## Pinned versions
Docker base image `freqtradeorg/freqtrade:2026.11_freqai@sha256:3faf7ae7…` (Python 3.14.10, Freqtrade 2026.11,
LightGBM 4.7.0, XGBoost 3.4.1, scikit-learn 1.9.1, pandas 3.1.1, ccxt 4.5.94). Local lock: `requirements.lock`
(Python 3.12.16). Dashboard: exact npm pins in `frontend/package.json`.
