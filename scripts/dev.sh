#!/bin/sh
# Start the whole dev stack: backend/run.sh (TBC emulator 8200, merchants 8101-8103, orchestrator 8000)
# and the Vite dev server (5173). Ctrl+C stops everything. Supabase (54321-54323) is started separately:
# `supabase start` (or `make db-start`).
set -eu

ROOT=$(cd "$(dirname "$0")/.." && pwd)

busy=""
for port in 8000 8101 8102 8103 8200 5173; do
	if command -v lsof >/dev/null 2>&1 && lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
		busy="$busy $port"
	fi
done
if [ -n "$busy" ]; then
	echo "Ports already in use:$busy" >&2
	echo "Another DARAJI stack is probably running. Stop it, or find the process with: lsof -nP -iTCP:<port> -sTCP:LISTEN" >&2
	exit 1
fi

if [ ! -x "$ROOT/backend/.venv/bin/python" ]; then
	echo "backend/.venv is missing: run 'make setup' first." >&2
	exit 1
fi
if [ ! -d "$ROOT/frontend/node_modules" ]; then
	echo "frontend/node_modules is missing: run 'make setup' first." >&2
	exit 1
fi
[ -f "$ROOT/backend/.env.local" ] || echo "note: backend/.env.local not found, using defaults (see docs/SETUP.md)" >&2

pids=""
cleanup() {
	trap - INT TERM EXIT
	# shellcheck disable=SC2086
	[ -n "$pids" ] && kill $pids 2>/dev/null || true
	wait 2>/dev/null || true
}
trap cleanup INT TERM EXIT

"$ROOT/backend/run.sh" &
pids="$pids $!"
(cd "$ROOT/frontend" && exec npm run dev) &
pids="$pids $!"

echo "DARAJI: frontend http://localhost:5173  API http://localhost:8000/docs  (Ctrl+C stops all)"
wait
