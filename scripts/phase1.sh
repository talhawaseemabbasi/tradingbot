#!/usr/bin/env bash
# Phase 1 (V1 completion) job: resumable by re-running; each step logs to reports/runs/phase1/.
set -u
cd "$(dirname "$0")/.."
mkdir -p reports/runs/phase1
step() { echo "[$(date -u +%H:%M:%S)] $*"; }
step "development batch (current code: baselines, LightGBM, Random Forest, stress, slippage, dropped fills, diagnostics)"
python scripts/research.py run --period development > reports/runs/phase1/research.log 2>&1; echo "    exit=$?"
step "behaviour-equivalence check: pre-refactor vs current LightGBM trades"
python scripts/compare_runs.py reports/runs/reference_prerefactor/lgbm reports/runs/development/lgbm > reports/runs/phase1/equivalence.txt 2>&1; echo "    exit=$?"
step "lookahead / recursive analysis + truncation test"
python scripts/research.py analysis > reports/runs/phase1/analysis.log 2>&1; echo "    exit=$?"
step "full test suite in Docker"
python -m pytest -q -p no:cacheprovider --junitxml=reports/junit.xml > reports/runs/phase1/tests.log 2>&1; echo "    exit=$?"
python scripts/test_summary.py
step "report"
python scripts/report.py > reports/runs/phase1/report.log 2>&1; echo "    exit=$?"
step "phase1 done"
