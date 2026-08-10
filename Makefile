# AgentMesh Makefile
#
# Targets:
#   make install         Install Python package (editable) + dev tools
#   make dev             Install everything needed for day-to-day development
#   make lint            Run ruff + mypy
#   make format          Apply black + isort formatting
#   make format-check    Verify formatting without changing files
#   make test            Run the full test suite
#   make test-unit       Run unit tests only
#   make test-integration  Run integration tests only
#   make test-e2e        Run end-to-end tests only
#   make build           Build the Python wheel/sdist
#   make docker          Build the AgentMesh API Docker image
#   make run             Start the API server on http://localhost:8000
#   make stop            Stop the Docker compose stack (if running)
#   make clean           Remove build artefacts and caches
#   make publish         Publish the package + push the Docker image

PYTHON      ?= python
PIP         ?= $(PYTHON) -m pip
PYTEST      ?= $(PYTHON) -m pytest
DOCKER      ?= docker
IMAGE_NAME  ?= agentmesh/agentmesh
IMAGE_TAG   ?= latest

.PHONY: install dev lint format format-check test test-unit test-integration test-e2e \
	build docker run stop clean publish

## ---- dependency management ------------------------------------------------

install: ## Install the package (editable) with dev dependencies
	$(PIP) install -e ".[dev]"
	$(PIP) install -e sdk/python
	pre-commit install

dev: install ## Full developer setup (Python + pre-commit + TS SDK deps)
	cd sdk/typescript && npm ci

## ---- quality gates --------------------------------------------------------

lint: ## Run ruff and mypy
	ruff check src/ sdk/python tests/
	mypy src/ --ignore-missing-imports

format: ## Auto-format with black + isort
	black src/ sdk/python tests/
	isort --profile black src/ sdk/python tests/

format-check: ## Verify formatting is clean
	black --check src/ sdk/python tests/
	isort --check-only --profile black src/ sdk/python tests/

## ---- testing --------------------------------------------------------------

test: ## Full test suite (unit + integration + e2e)
	$(PYTEST) tests/ -v --tb=short

test-unit: ## Unit tests only
	$(PYTEST) tests/unit -v --tb=short

test-integration: ## Integration tests only
	$(PYTEST) tests/integration -v --tb=short

test-e2e: ## End-to-end tests only
	$(PYTEST) tests/e2e -v --tb=short

## ---- build & package ------------------------------------------------------

build: ## Build wheel + sdist
	$(PYTHON) -m hatchling build

docker: ## Build the API Docker image
	$(DOCKER) build -t $(IMAGE_NAME):$(IMAGE_TAG) -f deploy/docker/Dockerfile .

## ---- run / stop -----------------------------------------------------------

run: ## Start the API server
	$(PYTHON) -m agentmesh.api.server

stop: ## Stop the full-stack Docker compose stack
	cd deploy/docker && $(DOCKER) compose down

## ---- maintenance ----------------------------------------------------------

clean: ## Remove build artefacts and caches
	rm -rf build/ dist/ *.egg-info .pytest_cache .mypy_cache .ruff_cache
	find . -type d -name "__pycache__" -prune -exec rm -rf {} +
	cd sdk/typescript && rm -rf dist/ node_modules/

publish: ## Build, publish the Python package and push the Docker image
	$(PYTHON) -m hatchling build
	$(PIP) publish
	$(DOCKER) push $(IMAGE_NAME):$(IMAGE_TAG)
