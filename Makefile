# DARAJI developer commands. Run from the repo root. Needs: uv, Node.js + npm, Supabase CLI, Docker.
# `make check` is what CI runs (.github/workflows/ci.yml). Details: docs/SETUP.md.

UV ?= uv
NPM ?= npm
SUPABASE ?= supabase
API_URL ?= http://localhost:8000

.PHONY: help setup dev db-start db-stop db-reset test test-backend test-frontend lint lint-backend lint-frontend \
	format build check api-docs

help:
	@echo "make setup      install backend (uv sync) and frontend (npm ci) dependencies"
	@echo "make db-start   start local Supabase (Docker); migrations are applied on first start"
	@echo "make db-reset   wipe the local database and re-apply supabase/migrations + seed.sql"
	@echo "make db-stop    stop local Supabase"
	@echo "make dev        run the backend stack (8000, 8101-8103, 8200) and the frontend (5173)"
	@echo "make test       backend pytest (no live LLM) + frontend vitest (no live API)"
	@echo "make lint       ruff check + ruff format --check + oxlint"
	@echo "make format     ruff format (backend)"
	@echo "make build      frontend type-check + production bundle"
	@echo "make check      lint + test + build (what CI runs)"
	@echo "make api-docs   regenerate docs/API.md from a running backend (API_URL=$(API_URL))"

setup:
	cd backend && $(UV) sync
	cd frontend && $(NPM) ci

dev:
	./scripts/dev.sh

db-start:
	$(SUPABASE) start

db-stop:
	$(SUPABASE) stop

db-reset:
	$(SUPABASE) db reset

test: test-backend test-frontend

# DB tests need local Postgres (`make db-start`); without it they are skipped, not failed.
test-backend:
	cd backend && $(UV) run pytest -q -m "not llm"

test-frontend:
	cd frontend && npx vitest run --exclude src/api/live.test.ts --exclude 'e2e/**'

lint: lint-backend lint-frontend

lint-backend:
	cd backend && $(UV) run ruff check . && $(UV) run ruff format --check .

lint-frontend:
	cd frontend && $(NPM) run lint

format:
	cd backend && $(UV) run ruff format .

build:
	cd frontend && $(NPM) run build

check: lint test build

api-docs:
	python3 scripts/gen_api_docs.py --url $(API_URL)/openapi.json --out docs/API.md
