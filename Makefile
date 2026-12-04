# TradeMind AI - operator commands. PAPER is the default everywhere.
# RUNTIME=docker (default; uses the `tradebot` image) or RUNTIME=local (uses .venv, see README).
RUNTIME ?= docker
SHELL := /bin/bash

ifeq ($(RUNTIME),docker)
  RUN := docker compose run --rm --no-deps --entrypoint ""
  PY  := $(RUN) tradebot python
  FT  := $(RUN) tradebot freqtrade
  # report generation also rewrites README.md's status block; only this one-off container gets README mounted
  REPORT_PY := $(RUN) -v ./README.md:/workspace/README.md tradebot python
else
  PY  := PYTHONPATH=backend .venv/bin/python
  FT  := PYTHONPATH=backend .venv/bin/freqtrade
  REPORT_PY := $(PY)
endif
HOSTPY := PYTHONPATH=backend python3

# SQLite WAL locking is not reliable across the host <-> Docker VM file-sharing boundary, so commands that touch the
# state databases run INSIDE the running tradebot container; the host is used only when the bot is not running.
BOT_UP = docker ps --format '{{.Names}}' 2>/dev/null | grep -qx tradebot
TM_EXEC = docker compose exec -T tradebot python scripts/tm.py
TM_TTY = docker compose exec tradebot python scripts/tm.py
EXP_SERVICES = tradebot-exp-bo1h tradebot-exp-bo4h tradebot-exp-mom4h tradebot-exp-adapt4h tradebot-exp-bo4hv3

.DEFAULT_GOAL := help
.PHONY: help setup setup-local data test lint backtest holdout analysis report validate paper paper-local \
        train research research-holdout dashboard backup restore live-check security test-local \
        dashboard status logs stop kill unkill emergency-stop risk-reset paper-report live-preflight live \
        compose-check frontend experiments experiments-verify daily testnet-plan testnet-check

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

report validate:  ## V1 metrics + V2/V3 reports, VALIDATION_GATE.json, LIVE_READINESS_REPORT.md, README status -> reports/
	$(PY) scripts/report.py
	$(REPORT_PY) scripts/report_v3.py

research:  ## V2 pre-registered research (strategy families, ML, signal study, gates, stress) -> reports/research_v2
	$(PY) scripts/research_v2.py run

train:  ## V2 ML studies only (meta-labelling, direct models); production FreqAI retrains inside the bot
	$(PY) scripts/research_v2.py run --stages ml,gates

research-holdout:  ## open the LOCKED V2 holdout once (refuses unless a candidate passed every development gate)
	$(PY) scripts/research_v2.py holdout --confirm

paper:  ## start paper stack: tradebot (V2 decision engine), AI shadow, scheduler/watchdog, read-only API/dashboard
	@test -f .env || python3 scripts/setup.py
	docker compose up -d tradebot tradebot-ai-shadow tradebot-scheduler tradebot-api $(EXP_SERVICES)
	@echo "Paper bot: container 'tradebot'. Dashboard/API: http://127.0.0.1:8090 (token in .env)"

dashboard: frontend  ## build the dashboard and (re)start the API that serves it
	docker compose up -d tradebot-api
	@echo "Open http://127.0.0.1:8090 and paste TRADEMIND_API_TOKEN from .env"

MODE ?= paper

backup:  ## consistent snapshot of state DBs (user_data/backups/<MODE>/<ts>); MODE=paper by default
	$(PY) scripts/backup_cli.py backup $(MODE)

restore:  ## restore a snapshot (stops the bot first): make restore BACKUP=user_data/backups/paper/<ts>
	@test -n "$(BACKUP)" || (echo "usage: make restore BACKUP=user_data/backups/paper/<ts>"; exit 2)
	docker compose stop tradebot
	$(PY) scripts/backup_cli.py restore $(MODE) $(BACKUP)

security:  ## secret scan, config hardening, pip-audit + npm audit -> reports/security_status.json
	.venv/bin/python scripts/security_check.py

test-local:  ## test suite in the local .venv
	PYTHONPATH=backend .venv/bin/python -m pytest -q -p no:cacheprovider

live-check: live-preflight  ## alias: every live prerequisite (expected to FAIL until the checklist is complete)

paper-local:  ## run paper trading in the foreground from .venv (no Docker)
	set -a; source .env; set +a; $(FT) trade --config config.paper.json --strategy TradeMindStrategy \
	  --freqaimodel TradeMindLGBMRegressor --logfile user_data/logs/paper/freqtrade.log

frontend:  ## build the dashboard (served by tradebot-api at http://127.0.0.1:8090)
	cd frontend && npm ci && npm run build

status:  ## risk / kill switch / heartbeat / last decisions
	@if $(BOT_UP); then $(TM_EXEC) status; else $(HOSTPY) scripts/tm.py status; fi

logs:  ## follow paper bot + scheduler logs
	docker compose logs -f --tail 200 tradebot tradebot-scheduler

stop:  ## graceful stop of paper services incl. experiment accounts (positions are NOT liquidated)
	docker compose stop tradebot tradebot-ai-shadow tradebot-scheduler tradebot-api $(EXP_SERVICES)

kill:  ## ENGAGE persistent kill switch (blocks entries; exits/stops stay managed)
	@if $(BOT_UP); then $(TM_EXEC) kill --reason "$${REASON:-manual kill switch}"; \
	else $(HOSTPY) scripts/tm.py kill --reason "$${REASON:-manual kill switch}"; fi

emergency-stop: kill  ## kill switch, then stop every trading process incl. experiment bots (no liquidation; docs/RUNBOOK.md)
	docker compose stop tradebot tradebot-ai-shadow $(EXP_SERVICES)

unkill:  ## disengage kill switch (interactive, human review)
	@if $(BOT_UP); then $(TM_TTY) unkill; else $(HOSTPY) scripts/tm.py unkill; fi

risk-reset:  ## clear a halt after review: make risk-reset KIND=max_drawdown
	$(PY) scripts/tm.py risk-reset $(KIND)

paper-report:  ## paper-trading evidence (days, continuity, incidents) -> reports/paper_evidence.json
	@if $(BOT_UP); then $(TM_EXEC) paper-report; else $(HOSTPY) scripts/tm.py paper-report; fi

live-preflight:  ## check every live prerequisite (expected to FAIL until the checklist is complete)
	docker compose --profile live run --rm --no-deps --entrypoint "" tradebot-live python scripts/tm.py --mode live live-preflight

live:  ## GATED: preflight + interactive confirmation + single-use activation, then start tradebot-live
	@echo "LIVE TRADING USES REAL MONEY. See docs/LIVE_CHECKLIST.md."
	docker compose --profile live run --rm --no-deps --entrypoint "" tradebot-live python scripts/tm.py --mode live live-activate
	docker compose --profile live up -d tradebot-live

experiments:  ## V3 forward experiment accounts: status table (experimental paper evidence, never production validation)
	docker compose exec -T tradebot-scheduler python scripts/experiments.py status

experiments-verify:  ## verify frozen experiment configs (hashes) - refuses edited experiments
	$(HOSTPY) scripts/v3_experiments.py verify

daily:  ## ONE daily monitoring command: containers, heartbeats, halts, data freshness, backups, experiments
	@docker ps -a --filter name=tradebot --format 'table {{.Names}}\t{{.Status}}'
	@docker compose exec -T tradebot-scheduler python scripts/daily_check.py; rc=$$?; \
	docker compose exec -T tradebot-scheduler python scripts/experiments.py status; exit $$rc

testnet-plan:  ## list the Binance SPOT TESTNET execution checks (no network)
	$(HOSTPY) scripts/testnet_check.py plan

testnet-check:  ## run the TESTNET checks (needs .env.testnet with TESTNET keys you created; tiny test orders, no real money)
	@test -x .venv/bin/python || (echo "run 'make setup-local' first (the checker runs on the host so .env.testnet is never mounted into containers)"; exit 2)
	.venv/bin/python scripts/testnet_check.py run --execute

compose-check:  ## validate docker compose config
	docker compose config --quiet && echo OK
