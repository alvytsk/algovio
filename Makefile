SHELL := /bin/bash
.DEFAULT_GOAL := help

COMPOSE ?= docker compose
UV      ?= uv
PNPM    ?= pnpm

# `docker compose` reads .env automatically; make sure it exists before any
# compose target runs.
.PHONY: env
env: ## Create .env from .env.example if missing
	@test -f .env || (cp .env.example .env && echo "created .env from .env.example")

# ----------------------------------------------------------------- lifecycle

.PHONY: up
up: env ## Build and start the whole local stack
	$(COMPOSE) up --build -d
	@echo ""
	@echo "  web      http://localhost:3000"
	@echo "  api      http://localhost:8000     (docs: /docs)"
	@echo "  garage   http://localhost:3900     (admin API: http://localhost:3903)"
	@echo ""
	@echo "  Next:  make seed"

.PHONY: down
down: ## Stop the stack (keeps volumes)
	$(COMPOSE) down --remove-orphans

.PHONY: build
build: env ## Build all images
	$(COMPOSE) build

.PHONY: logs
logs: ## Follow logs of all services
	$(COMPOSE) logs -f --tail=100

.PHONY: ps
ps: ## Show service status
	$(COMPOSE) ps

.PHONY: reset
reset: ## Stop the stack and delete all volumes (destroys the local database)
	$(COMPOSE) down --volumes --remove-orphans
	rm -rf .data

# ----------------------------------------------------------------- data

.PHONY: migrate
migrate: ## Apply database migrations inside the api container
	$(COMPOSE) run --rm api alembic upgrade head

.PHONY: migration
migration: ## Autogenerate a migration: make migration m="add foo"
	$(COMPOSE) run --rm api alembic revision --autogenerate -m "$(m)"

.PHONY: seed
seed: ## Seed problems into PostgreSQL and upload hidden tests to Garage (idempotent)
	$(COMPOSE) run --rm api python -m app.cli.seed

.PHONY: shell
shell: ## Open a shell in the api container
	$(COMPOSE) run --rm api bash

# The runtime image deliberately carries no repository content and no pytest,
# so validation runs in the `test` target. That is what makes this assert the
# *pinned* Python 3.13 and Node 24 rather than whatever the host happens to have.
.PHONY: validate-content
validate-content: ## Execute every reference solution in the pinned sandbox runtimes
	docker build -f infrastructure/docker/sandbox.Dockerfile --target test -t algovio-sandbox-test .
	docker run --rm algovio-sandbox-test \
		python -m pytest services/api/tests/test_content_validation.py -v -p no:cacheprovider

# ----------------------------------------------------------------- quality

.PHONY: install
install: ## Install backend and frontend dependencies
	$(UV) sync --all-packages
	$(PNPM) install

.PHONY: format
format: ## Format backend (ruff) and frontend (biome) sources
	$(UV) run ruff format .
	$(UV) run ruff check --fix .
	$(PNPM) exec biome check --write .

.PHONY: lint
lint: ## Lint backend (ruff) and frontend (biome) sources
	$(UV) run ruff format --check .
	$(UV) run ruff check .
	$(PNPM) exec biome ci .

.PHONY: typecheck
typecheck: ## Type-check backend (mypy) and frontend (tsc)
	$(UV) run mypy .
	$(PNPM) run typecheck

.PHONY: test
test: test-backend test-frontend ## Run all tests

.PHONY: test-backend
test-backend: ## Run backend + sandbox tests
	$(UV) run pytest

.PHONY: test-frontend
test-frontend: ## Run frontend tests
	$(PNPM) run test

.PHONY: check
check: lint typecheck test ## Run the full validation suite
	@echo "all checks passed"

.PHONY: hooks
hooks: ## Install git hooks (lefthook)
	$(PNPM) exec lefthook install

.PHONY: smoke
smoke: ## End-to-end smoke test against a running stack
	./scripts/smoke.sh

.PHONY: help
help: ## Show this help
	@grep -hE '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'
