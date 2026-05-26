.PHONY: help install lint format test test-cov serve worker demo db-init db-upgrade db-revision docker-build docker-up docker-down clean

PYTHON := python3
VENV := .venv

help:  ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-20s\033[0m %s\n", $$1, $$2}'

install:  ## Create venv and install dev extras
	$(PYTHON) -m venv $(VENV)
	$(VENV)/bin/pip install --upgrade pip
	$(VENV)/bin/pip install -e ".[dev]"

lint:  ## Run ruff + mypy
	$(VENV)/bin/ruff check src tests
	$(VENV)/bin/mypy src

format:  ## Format with black + ruff --fix
	$(VENV)/bin/black src tests
	$(VENV)/bin/ruff check --fix src tests

test:  ## Run pytest
	$(VENV)/bin/pytest -v

test-cov:  ## Run pytest with coverage
	$(VENV)/bin/pytest --cov=src/revops_hub --cov-report=html --cov-report=term

serve:  ## Run FastAPI app on :8000
	$(VENV)/bin/python -m revops_hub.cli.main serve

worker:  ## Run RQ worker
	$(VENV)/bin/python -m revops_hub.cli.main worker

demo:  ## Seed demo tenant + workflows and fire a sample Stripe event
	$(VENV)/bin/python -m revops_hub.cli.main demo

db-init:  ## Create tables (dev) and seed demo data
	$(VENV)/bin/python -m revops_hub.cli.main db-init

db-upgrade:  ## Run Alembic migrations to head
	$(VENV)/bin/alembic upgrade head

db-revision:  ## Create new Alembic revision (M="message")
	$(VENV)/bin/alembic revision --autogenerate -m "$(M)"

docker-build:  ## Build Docker image
	docker compose build

docker-up:  ## Start full stack: api, worker, postgres, redis
	docker compose up -d

docker-down:  ## Stop and remove containers + volumes
	docker compose down -v

clean:  ## Remove build artifacts & caches
	rm -rf build dist *.egg-info
	find . -type d -name "__pycache__" -exec rm -rf {} +
	find . -type d -name ".pytest_cache" -exec rm -rf {} +
	find . -type d -name ".ruff_cache" -exec rm -rf {} +
	find . -type d -name ".mypy_cache" -exec rm -rf {} +
	rm -rf htmlcov .coverage
