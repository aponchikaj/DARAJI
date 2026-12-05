#!/usr/bin/env bash
# All five processes: TBC emulator 8200, merchants 8101/8102/8103, orchestrator 8000. Ctrl+C stops them all.
set -e
cd "$(dirname "$0")"
PY=${PY:-.venv/bin/python}
trap 'kill $(jobs -p) 2>/dev/null' EXIT INT TERM
$PY -m uvicorn daraji_backend.emulator.app:app --port 8200 &
MERCHANT_ID=merchant_a $PY -m daraji_backend.merchants.server &
MERCHANT_ID=merchant_b $PY -m daraji_backend.merchants.server &
MERCHANT_ID=merchant_c $PY -m daraji_backend.merchants.server &
$PY -m uvicorn daraji_backend.main:app --port 8000 &
wait
