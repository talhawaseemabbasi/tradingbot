# TradeMind AI - operator commands. PAPER is the default everywhere.
# RUNTIME=docker (default; uses the `tradebot` image) or RUNTIME=local (uses .venv, see README).
RUNTIME ?= docker
SHELL := /bin/bash

ifeq ($(RUNTIME),docker)
  RUN := docker compose run --rm --no-deps --entrypoint ""
  PY  := $(RUN) tradebot python
  FT  := $(RUN) tradebot freqtrade
else
  PY  := PYTHONPATH=backend .venv/bin/python
  FT  := PYTHONPATH=backend .venv/bin/freqtrade
endif
HOSTPY := PYTHONPATH=backend python3

.DEFAULT_GOAL := help
.PHONY: help setup setup-local data test lint backtest holdout analysis report validate paper paper-local \
        dashboard status logs stop kill unkill emergency-stop risk-reset paper-report live-preflight live \
        compose-check frontend

help:  ## list commands
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  %-16s %s\n", $$1, $$2}'

setup:  ## create .env (random local creds), state dirs, build the tradebot image
	python3 scripts/setup.py
	docker compose build

setup-local:  ## optional native venv (Python 3.12+) with pinned dependencies
	python3 scripts/setup.py
	python3.12 -m venv .venv && .venv/bin/pip install -r requirements.lock && .venv/bin/pip install -e .

data:  ## download public OHLCV + quality checks + manifest (reports/data_manifest.json)
	$(PY) scripts/data.py

test:  ## run the test suite (no network, no trading) and record a summary for the gate report
	$(PY) -m pytest -q --junitxml=reports/junit.xml; rc=$$?; $(PY) scripts/test_summary.py; exit $$rc

lint:  ## ruff lint + compose config validation
	$(PY) -m ruff check backend scripts tests user_data/strategies user_data/freqaimodels
	docker compose config --quiet && echo "docker compose config: OK"

backtest:  ## development-period research: model vs cash/buy&hold/random/EMA + cost/missed-fill stress
	$(PY) scripts/research.py run --period development

holdout:  ## evaluate the LOCKED holdout once the design is frozen (access is logged)
	$(PY) scripts/research.py run --period holdout --confirm-holdout

analysis:  ## Freqtrade lookahead-analysis + recursive-analysis
	$(PY) scripts/research.py analysis

report validate:  ## metrics, regimes, bootstrap CIs and preregistered gates -> reports/
	$(PY) scripts/report.py

paper:  ## start paper trading (dry-run) + read-only API/dashboard in the background
	@test -f .env || python3 scripts/setup.py
	docker compose up -d tradebot tradebot-api
	@echo "Paper bot: container 'tradebot'. Dashboard/API: http://127.0.0.1:8090 (token in .env)"

paper-local:  ## run paper trading in the foreground from .venv (no Docker)
	set -a; source .env; set +a; $(FT) trade --config config.paper.json --strategy TradeMindStrategy \
	  --freqaimodel TradeMindLGBMRegressor --logfile user_data/logs/paper/freqtrade.log

frontend:  ## build the dashboard (served by tradebot-api at http://127.0.0.1:8090)
	cd frontend && npm ci && npm run build

status:  ## risk / kill switch / heartbeat / last decisions
	$(HOSTPY) scripts/tm.py status

logs:  ## follow paper bot logs
	docker compose logs -f --tail 200 tradebot

stop:  ## graceful stop of paper services (positions are NOT liquidated)
	docker compose stop tradebot tradebot-api

kill:  ## ENGAGE persistent kill switch (blocks entries; exits/stops stay managed)
	$(HOSTPY) scripts/tm.py kill --reason "$${REASON:-manual kill switch}"

emergency-stop: kill  ## kill switch, then stop the bot process (no liquidation; see docs/RUNBOOK.md)
	docker compose stop tradebot

unkill:  ## disengage kill switch (interactive, human review)
	$(HOSTPY) scripts/tm.py unkill

risk-reset:  ## clear a halt after review: make risk-reset KIND=max_drawdown
	$(PY) scripts/tm.py risk-reset $(KIND)

paper-report:  ## paper-trading evidence (days, continuity, incidents) -> reports/paper_evidence.json
	$(HOSTPY) scripts/tm.py paper-report

live-preflight:  ## check every live prerequisite (expected to FAIL until the checklist is complete)
	docker compose --profile live run --rm --no-deps --entrypoint "" tradebot-live python scripts/tm.py --mode live live-preflight

live:  ## GATED: preflight + interactive confirmation + single-use activation, then start tradebot-live
	@echo "LIVE TRADING USES REAL MONEY. See docs/LIVE_CHECKLIST.md."
	docker compose --profile live run --rm --no-deps --entrypoint "" tradebot-live python scripts/tm.py --mode live live-activate
	docker compose --profile live up -d tradebot-live

compose-check:  ## validate docker compose config
	docker compose config --quiet && echo OK
