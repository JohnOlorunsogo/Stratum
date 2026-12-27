COMPOSE = docker compose -f infra/compose/compose.yaml

.PHONY: setup up down dev migrate seed code operator generate lint types unit unit-core unit-js test-databases journeys faults size load check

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

# CORE_TESTS_PART=2/3 runs the second third, which is how the pipeline shares them out
unit: ## Core tests run in 4 processes, each with a test database of its own
	$(MAKE) -j2 unit-core unit-js

unit-core: test-databases
	cd services/core && uv run pytest -q -n 4 --dist worksteal

unit-js:
	pnpm test

test-databases:
	@for n in 1 2 3; do $(COMPOSE) exec -T postgres psql -qAt -U postgres -c "SELECT 'CREATE DATABASE core_test_$$n OWNER core_owner' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'core_test_$$n')" | $(COMPOSE) exec -T postgres psql -q -U postgres; done

journeys: ## Needs `make dev` running
	pnpm --filter journeys test

faults: ## Kills real processes. Uses the test database, so do not run it beside `make unit`
	cd services/core && uv run python ../../tests/faults/faults.py

size: ## Speed with 50,000 tasks. Alone, because anything beside it counts too
	cd services/core && CORE_REQUESTS_A_MINUTE=100000 uv run pytest -q -s tests/speed_of_reads_and_writes.py

load: ## Twice the expected peak. Alone, like `make size`
	cd services/core && uv run python ../../tests/load/load.py

check: ## What the pipeline runs, apart from journeys
	$(MAKE) -j4 lint types unit
