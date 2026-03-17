# Local Setup

## Preferred workflow

```bash
cp .env.example .env
python -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -e .[dev]
docker compose up -d postgres
make migrate
make bot
```

## Optional reporting

```bash
docker compose up -d airflow
make report YEAR=2026 MONTH=3
```

## First-time channel registration

Before the live bot can ingest a channel, register it:

```bash
make register-channel GUILD_ID=123 GUILD_NAME="My Server" CHANNEL_ID=456 CHANNEL_NAME="analyst-calls" ANALYST_NAME="Iceberg"
```

Then optionally backfill:

```bash
make backfill CHANNEL_ID=456
```

## Smoke test without Discord

```bash
make seed-demo
make report YEAR=2026 MONTH=3
```
