# SeaStar developer entrypoints. Run `make help` for the list.
SHELL := /bin/bash
.DEFAULT_GOAL := help

PYTHON ?= $(shell if [ -x .venv/bin/python ]; then echo .venv/bin/python; else command -v python3; fi)
PIP ?= $(PYTHON) -m pip
PYTEST ?= $(PYTHON) -m pytest
NPM ?= npm

.PHONY: help setup quickstart install install-dev tools web-install web-build web-dev dev prod agent test e2e test-all ui-smoke docker-build docker-up docker-up-build docker-down clean

help: ## Show this help
	@awk 'BEGIN {FS = ":.*##"} /^[a-zA-Z0-9_-]+:.*##/ {printf "  %-14s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

setup: ## One-command local bootstrap (venv, deps, frontend build, MediaMTX binary)
	./scripts/setup.sh

quickstart: ## One-command Docker deployment (pulls GHCR image, prints URL & token)
	./scripts/quickstart.sh

install: ## Install runtime Python dependencies
	$(PIP) install -r requirements.txt

install-dev: ## Install runtime + test dependencies
	$(PIP) install -r requirements-dev.txt

tools: ## Download the pinned MediaMTX binary into .tools/mediamtx
	./scripts/install-tools.sh

web-install: ## Install frontend dependencies
	cd web && $(NPM) ci --ignore-scripts --no-audit --no-fund

web-build: ## Build frontend into web/dist (served by FastAPI)
	cd web && $(NPM) run build

web-dev: ## Run Vite dev server on :8000 (proxies /__api to :3700)
	cd web && $(NPM) run dev

dev: ## Development mode: start web + agent locally (scripts/run.sh dev)
	./scripts/run.sh dev

prod: ## Production mode on this host (uvicorn workers + agent, fail-fast checks)
	./scripts/run.sh prod

agent: ## Run only the SeaStar agent (foreground)
	$(PYTHON) -m vms.agent

test: ## Run fast test suite (all non-E2E tests)
	$(PYTEST) tests/ -q -m "not e2e"

e2e: ## Run real end-to-end test (agent + MediaMTX + ffmpeg; needs binaries)
	$(PYTEST) tests/test_e2e.py -q -m e2e -s

test-all: ## Run every pytest test including E2E
	$(PYTEST) tests/ -q

ui-smoke: ## Run the Chrome/CDP UI smoke test against a running instance (optional)
	node tests/e2e.mjs

docker-build: ## Build the container image
	docker build -t seastart:latest .

docker-up: ## Start with Docker Compose (pulls prebuilt image, reads .env if present)
	docker compose up -d

docker-up-build: ## Build locally and start with Docker Compose
	docker compose up -d --build

docker-down: ## Stop the Docker Compose stack
	docker compose down

clean: ## Remove Python caches and temporary test artifacts
	find . -path ./web/node_modules -prune -o -type d -name __pycache__ -print0 | xargs -0 rm -rf
	rm -rf .pytest_cache .pytest_tmp tests/.pytest_cache reports
