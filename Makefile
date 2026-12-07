# Requires: uv (https://docs.astral.sh/uv/), docker compose.
SHELL := /bin/bash
UV ?= uv
PY := $(UV) run --directory control_api
COMPOSE := docker compose -f deploy/docker-compose.yml --env-file .env
TEST_COMPOSE := docker compose -f deploy/docker-compose.test.yml
DEV_ENV := ENV=development DATABASE_URL=postgresql+asyncpg://vpn:devpassword@localhost:5432/vpn REDIS_URL=redis://localhost:6379/0

.PHONY: install dev dev-deps test test-sqlite test-agent lint format typecheck audit migrate migrate-dev seed create-admin \
        up down logs backup requirements build

install:  ## Install all dependencies (incl. dev) into .venv
	$(UV) sync

dev-deps:  ## Start local Postgres + Redis
	docker compose -f deploy/docker-compose.dev.yml up -d --wait

dev: dev-deps migrate-dev  ## Run the API with auto-reload against local Postgres/Redis
	cd control_api && $(DEV_ENV) $(UV) run uvicorn app.main:app --reload --port 8000

migrate-dev:
	cd control_api && $(DEV_ENV) $(UV) run alembic upgrade head

test:  ## Full test suite against disposable Postgres + Redis
	$(TEST_COMPOSE) up -d --wait
	cd control_api && TEST_DATABASE_URL=postgresql+asyncpg://vpn:test@localhost:55432/vpn_test \
		TEST_REDIS_URL=redis://localhost:56379/0 $(UV) run pytest --cov --cov-config=../pyproject.toml; \
		status=$$?; cd .. && $(TEST_COMPOSE) down -v; exit $$status
	$(MAKE) test-agent

test-sqlite:  ## Fast tests without Docker (SQLite + in-memory cache)
	cd control_api && $(UV) run pytest --cov --cov-config=../pyproject.toml
	$(MAKE) test-agent

test-agent:
	cd node_agent && $(UV) run pytest --cov=app --cov-fail-under=85

lint:  ## ruff + format check + mypy
	$(UV) run ruff check control_api node_agent
	$(UV) run ruff format --check control_api node_agent
	$(MAKE) typecheck

typecheck:
	cd control_api && $(UV) run mypy app
	cd node_agent && $(UV) run mypy app

format:
	$(UV) run ruff check --fix control_api node_agent
	$(UV) run ruff format control_api node_agent

audit:  ## Vulnerability scan of pinned dependencies
	$(UV) export --no-hashes --no-emit-project -o /tmp/vpn-requirements.txt -q
	$(UV) run pip-audit -r /tmp/vpn-requirements.txt --strict

requirements:  ## Regenerate requirements.txt (used by Vercel)
	$(UV) export --no-dev --no-hashes --no-emit-project -o requirements.txt -q

build:
	docker build -f control_api/Dockerfile -t vpn-control-api:latest .

up:  ## Start the production stack
	$(COMPOSE) up -d --build

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f --tail=200 control-api worker

migrate:  ## Apply Alembic migrations (production stack)
	$(COMPOSE) run --rm control-api alembic upgrade head

seed:  ## Insert plans (+ a sample server in maintenance)
	$(COMPOSE) run --rm control-api python -m scripts.seed --sample-server

create-admin:  ## make create-admin EMAIL=you@example.com  (prompts for password, prints TOTP URI)
	$(COMPOSE) run --rm control-api python -m scripts.create_admin --email "$(EMAIL)"

backup:  ## pg_dump to deploy/backups/vpn-YYYYmmdd-HHMM.dump
	$(COMPOSE) exec -T postgres sh -c 'pg_dump -U $$POSTGRES_USER -d $$POSTGRES_DB -Fc' > deploy/backups/vpn-$$(date +%Y%m%d-%H%M).dump
