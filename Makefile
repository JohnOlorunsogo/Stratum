COMPOSE = docker compose -f infra/compose/compose.yaml

.PHONY: setup up down dev migrate seed code operator generate lint types unit journeys faults check

setup: ## Everything a clean clone needs
	corepack enable pnpm
	pnpm install --frozen-lockfile
	cd services/core && uv sync --frozen
	pnpm --filter journeys exec playwright install chromium
	$(MAKE) up migrate seed

up:
	$(COMPOSE) up -d --wait

down:
	$(COMPOSE) down

dev: up
	./scripts/dev.sh

migrate:
	cd services/core && uv run alembic upgrade head

seed:
	cd services/core && uv run python -m core.seed

code: ## The current sign-in code of everyone in the sample data
	@cd services/core && uv run python -m core.seed code

operator: ## For example: make operator do="held"
	@cd services/core && uv run python -m core.operator $(do)

generate: ## Rebuild the API description, the API client and the event schemas
	cd services/core && uv run python -m core.contracts
	pnpm --filter @stratum/api-client generate

lint:
	cd services/core && uv run ruff format --check . && uv run ruff check .
	pnpm lint

types:
	cd services/core && uv run mypy
	pnpm types

unit:
	cd services/core && uv run pytest -q
	pnpm test

journeys: ## Needs `make dev` running
	pnpm --filter journeys test

faults: ## Kills real processes. Uses the test database, so do not run it beside `make unit`
	cd services/core && uv run python ../../tests/faults/faults.py

check: ## What the pipeline runs, apart from journeys
	$(MAKE) -j4 lint types unit
