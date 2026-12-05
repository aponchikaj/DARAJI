#!/usr/bin/env bash
# ოთხივე პროცესი ერთად: ემულატორი 8200, მაღაზიები 8101/8102, orchestrator 8000. Ctrl+C აჩერებს ყველას.
set -e
cd "$(dirname "$0")"
PY=${PY:-.venv/bin/python}
trap 'kill $(jobs -p) 2>/dev/null' EXIT INT TERM
$PY -m uvicorn payments.tbc_emulator:app --port 8200 &
MERCHANT_ID=merchant_a $PY -m merchants.server &
MERCHANT_ID=merchant_b $PY -m merchants.server &
$PY -m uvicorn orchestrator.main:create_default_app --factory --port 8000 &
wait
