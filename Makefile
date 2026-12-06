SHELL := /bin/bash
COMPOSE := docker compose

.DEFAULT_GOAL := help

.PHONY: help up down restart logs ps rebuild migrate makemigration seed seed-diagnosis \
        api-shell test cov lint fmt gen-api fe-dev fe-test fe-e2e api-dev \
        assistant-dev assistant-build clean

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

.env: ## Create .env from template if missing
	@test -f .env || (cp .env.example .env && echo "created .env from .env.example")

up: .env ## Build and start the full stack (api + postgres + redis + web + caddy)
	$(COMPOSE) up -d --build

down: ## Stop the stack
	$(COMPOSE) down

restart: ## Restart the stack
	$(COMPOSE) restart

logs: ## Tail logs
	$(COMPOSE) logs -f --tail=200

ps: ## Show service status
	$(COMPOSE) ps

rebuild: ## Rebuild images without cache
	$(COMPOSE) build --no-cache

migrate: ## Apply DB migrations
	$(COMPOSE) exec api alembic upgrade head

makemigration: ## Autogenerate migration, usage: make makemigration m="add x"
	$(COMPOSE) exec api alembic revision --autogenerate -m "$(m)"

seed: ## Create default roles + bootstrap admin/user accounts
	$(COMPOSE) exec api python -m app.initial_data

seed-diagnosis: ## Seed the deterministic mock fleet, scripts and runbooks
	cd apps/api && python -m app.diagnosis.data.mock
	cd apps/api && python -m app.diagnosis.data.scripts
	cd apps/api && python -m app.diagnosis.data.runbooks

api-shell: ## Shell into the api container
	$(COMPOSE) exec api bash

test: ## Run backend tests
	cd apps/api && pytest -q

cov: ## Run backend tests with coverage (fails under 88%)
	cd apps/api && pytest -q --cov=app --cov-report=term --cov-fail-under=88

lint: ## Ruff check + format check
	cd apps/api && ruff check . && ruff format --check .

fmt: ## Ruff autofix + format
	cd apps/api && ruff check --fix . && ruff format .

gen-api: ## Regenerate the typed API client from the live OpenAPI schema
	cd apps/web && npm run gen:api

fe-dev: ## Run Next.js dev server
	cd apps/web && npm run dev

fe-test: ## Run frontend unit tests (vitest)
	cd apps/web && npm run test

fe-e2e: ## Run the SSE end-to-end test (starts api + web itself)
	cd apps/web && npm run e2e

api-dev: ## Run FastAPI dev server (local python)
	cd apps/api && uvicorn app.main:app --reload

assistant-dev: ## Run project-3 assistant web (Vue + Vite, mock SSE)
	cd apps/assistant-web && npm run dev

assistant-build: ## Typecheck and build project-3 assistant web
	cd apps/assistant-web && npm run build

clean: ## Remove containers, volumes and build artifacts
	$(COMPOSE) down -v
	rm -rf apps/web/.next apps/web/node_modules apps/api/.pytest_cache apps/api/.ruff_cache \
	       apps/assistant-web/dist apps/assistant-web/node_modules
