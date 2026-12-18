# SeaStar developer entrypoints.  Run `make help` for the list.
SHELL := /bin/bash
.DEFAULT_GOAL := help

PYTHON ?= $(shell if [ -x .venv/bin/python ]; then echo .venv/bin/python; elif [ -x /root/code/.venv/bin/python ]; then echo /root/code/.venv/bin/python; else command -v python3; fi)
PIP ?= $(PYTHON) -m pip
PYTEST ?= $(PYTHON) -m pytest
NPM ?= npm

.PHONY: help install install-dev web-install web-build web-dev dev agent test e2e test-all ui-e2e ui-zh-smoke docker-build docker-up docker-down clean

help: ## Show this help
	@awk 'BEGIN {FS = ":.*##"} /^[a-zA-Z0-9_-]+:.*##/ {printf "  %-14s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

install: ## Install runtime Python dependencies
	$(PIP) install -r requirements.txt

install-dev: ## Install runtime + test dependencies
	$(PIP) install -r requirements-dev.txt

web-install: ## Install frontend dependencies (npm ci, no native scripts)
	cd web && $(NPM) ci --ignore-scripts --no-audit --no-fund

web-build: ## Build frontend into web/dist (served by Flask)
	cd web && $(NPM) run build

web-dev: ## Run webpack-dev-server on :8000 (proxies /__api to :3700)
	cd web && $(NPM) run dev

dev: ## Start web (gunicorn) + agent locally using scripts/dev.sh
	./scripts/dev.sh

agent: ## Run only the SeaStar agent (foreground)
	$(PYTHON) -m vms.agent

test: ## Run fast test suite (all non-E2E tests: unit/API/scanner/worker; no e2e)
	$(PYTEST) tests/ -q -m "not e2e"

e2e: ## Run full end-to-end test (agent + MediaMTX + ffmpeg; needs binaries)
	$(PYTEST) tests/test_e2e.py -q -m e2e -s

test-all: ## Run every test including e2e
	$(PYTEST) tests/ -q

ui-e2e: ## Run standalone Playwright UI E2E (optional; not pytest; needs Playwright/ffmpeg/MediaMTX)
	PYTHON="$(PYTHON)" ./scripts/ui-e2e.sh e2e

ui-zh-smoke: ## Run standalone zh/en install+login Playwright smoke (optional; not pytest)
	PYTHON="$(PYTHON)" ./scripts/ui-e2e.sh zh-smoke

docker-build: ## Build the container image
	docker build -t seastart:midterm .

docker-up: ## Build and start with Docker Compose (reads .env if present)
	docker compose up -d --build

docker-down: ## Stop the Docker Compose stack and remove its containers/network
	docker compose down

clean: ## Remove Python caches and temporary test artifacts
	find . -path ./web/node_modules -prune -o -type d -name __pycache__ -print0 | xargs -0 rm -rf
	rm -rf .pytest_cache tests/.pytest_cache
