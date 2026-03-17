# Deployment

## Small VM recipe

This project is meant to run simply on a small Linux VM with Docker for PostgreSQL and a Python virtualenv for the app.

Example:

```bash
cp .env.example .env
python3.12 -m venv .venv
. .venv/bin/activate
pip install --upgrade pip
pip install -e .[dev]
docker compose up -d postgres
make migrate
python -m app.cli.main bot
```

Recommended production shape:

- run PostgreSQL with Docker Compose and a persistent volume
- run the bot under `systemd` or a process supervisor
- run `make report YEAR=... MONTH=...` from cron or optional Airflow
- back up the PostgreSQL volume regularly

Discord permissions:

- only request the message intents you need
- enable `MESSAGE CONTENT INTENT` only if your bot truly needs raw message text
- scope the bot to the analyst channels you actually ingest
