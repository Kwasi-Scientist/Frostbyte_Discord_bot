ifeq ($(OS),Windows_NT)
PYTHON ?= py -3
else
PYTHON ?= python3
endif
YEAR ?=
MONTH ?=
CHANNEL_ID ?=
GUILD_ID ?=
GUILD_NAME ?=
ANALYST_NAME ?=
CHANNEL_NAME ?=
PARSER_PROFILE ?= generic

ifeq ($(wildcard .venv/Scripts/python.exe),.venv/Scripts/python.exe)
VENV_PYTHON := .venv/Scripts/python.exe
else ifeq ($(wildcard .venv/Scripts/python),.venv/Scripts/python)
VENV_PYTHON := .venv/Scripts/python
else
VENV_PYTHON := .venv/bin/python
endif

.PHONY: setup db-up airflow-up migrate bot test lint typecheck backfill report recompute review-list health seed-demo register-channel

setup:
	$(PYTHON) -m venv .venv
	$(VENV_PYTHON) -m pip install --upgrade pip
	$(VENV_PYTHON) -m pip install -e .[dev]

db-up:
	docker compose up -d postgres

airflow-up:
	docker compose up -d airflow

migrate:
	$(VENV_PYTHON) -m alembic upgrade head

bot:
	$(VENV_PYTHON) -m app.cli.main bot

test:
	$(VENV_PYTHON) -m pytest -q

lint:
	$(VENV_PYTHON) -m ruff check .

typecheck:
	$(VENV_PYTHON) -m mypy app tests

backfill:
	$(VENV_PYTHON) -m app.cli.main backfill --channel-id $(CHANNEL_ID)

report:
	$(VENV_PYTHON) -m app.cli.main report --year $(YEAR) --month $(MONTH)

recompute:
	$(VENV_PYTHON) -m app.cli.main recompute

review-list:
	$(VENV_PYTHON) -m app.cli.main review-list

health:
	$(VENV_PYTHON) -m app.cli.main healthcheck

seed-demo:
	$(VENV_PYTHON) -m app.cli.main seed-demo

register-channel:
	$(VENV_PYTHON) -m app.cli.main register-channel --guild-id $(GUILD_ID) --guild-name "$(GUILD_NAME)" --channel-id $(CHANNEL_ID) --channel-name "$(CHANNEL_NAME)" --analyst-name "$(ANALYST_NAME)" --parser-profile $(PARSER_PROFILE)
