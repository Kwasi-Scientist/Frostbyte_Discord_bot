# Iceberg Discord Trade Bot

This repository ingests Discord analyst trade calls, stores the raw message trail in PostgreSQL, links follow-up messages to the correct trade conservatively, and computes monthly win rates with clear separation between official and research assumptions.

The stack is intentionally small and boring:

- `discord.py` for Discord ingestion
- SQLAlchemy 2.x plus Alembic for maintainable schema and migrations
- PostgreSQL for durable storage
- pytest, ruff, and mypy for basic safety rails
- optional Airflow for scheduled recompute and reporting only

## Quickstart

1. `cp .env.example .env`
2. `python -m venv .venv`
3. `.venv\Scripts\python -m pip install --upgrade pip`
4. `.venv\Scripts\python -m pip install -e .[dev]`
5. `docker compose up -d postgres`
6. `make migrate`
7. `make bot`

Optional reporting with Airflow:

1. `docker compose up -d airflow`
2. `make report YEAR=2026 MONTH=3`

## Local workflow

The preferred local workflow is:

```bash
cp .env.example .env
docker compose up -d postgres
make migrate
make bot
```

If you want the optional reporting scheduler locally:

```bash
docker compose up -d airflow
make report YEAR=2026 MONTH=3
```

## Make targets

- `make setup` creates `.venv` and installs the package with dev tools.
- `make db-up` starts PostgreSQL.
- `make migrate` applies Alembic migrations.
- `make bot` runs the live Discord listener.
- `make backfill CHANNEL_ID=...` backfills one registered channel.
- `make report YEAR=... MONTH=...` recomputes and prints the monthly summary.
- `make recompute` recomputes all known outcomes.
- `make review-list` inspects the manual review queue.
- `make health` checks database connectivity.
- `make seed-demo` inserts a small local demo lifecycle.

## What is official vs research mode?

Official mode is conservative:

- only confirmed add/DCA fills change cost basis
- unknown-size adds do not change official average entry
- possible DCA zones are stored for review but not applied
- win rate is `wins / (wins + losses)`

Research mode is separate:

- equal-lot or other simulation assumptions can be applied later
- simulated results are stored separately from official outcomes
- reports label the mode explicitly

## Repo layout

```text
.
├── app/
│   ├── bot/
│   ├── cli/
│   ├── config/
│   ├── db/
│   ├── models/
│   ├── parsing/
│   ├── resolution/
│   └── services/
├── airflow/
├── docker/
├── docs/
├── migrations/
├── scripts/
├── tests/
├── .env.example
├── docker-compose.yml
├── Makefile
└── pyproject.toml
```

## Key design decisions

- SQLAlchemy 2.x replaced direct `asyncpg` use because the project needs durable schema evolution, clearer data modeling, and the same query layer across CLI, bot, and reporting code.
- The data layer is a hybrid: ORM for entity lifecycle and auditability, simple Python aggregation for monthly summaries, and Alembic for schema changes.
- Message edits and deletes are modeled explicitly with a mutable `raw_messages` snapshot plus immutable `message_revisions`.
- Parser confidence, linkage confidence, signal completeness, and outcome certainty are all stored so low-confidence data goes to review instead of silently mutating official stats.
- Monthly metrics are cached in `monthly_metrics` and refreshed by `make report` or optional Airflow. The source of truth remains the event stream.

## Operations notes

- Register analyst channels before starting the live bot with `make register-channel ...`.
- Run `make backfill CHANNEL_ID=...` after registration to load historical messages.
- Use `make review-list` to inspect ambiguous messages.
- Run the bot continuously for live ingestion. Airflow is optional and not required for the listener.

Detailed documentation lives in:

- `docs/setup_local.md`
- `docs/architecture.md`
- `docs/scoring_strategy.md`
- `docs/dca_policy.md`
- `docs/operations.md`
- `docs/deployment.md`
- `docs/nontechnical_user_guide.md`
