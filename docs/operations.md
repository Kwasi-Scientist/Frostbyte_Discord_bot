# Operations

## Health and checks

- `make health` validates database connectivity.
- PostgreSQL has a Compose health check.
- Optional Airflow runs nightly recompute, monthly cache refresh, and review backlog checks.

## Idempotency and deduplication

- raw Discord messages are keyed by `discord_message_id`
- message revisions are deduplicated by message, revision kind, and content hash
- trade events are keyed by `raw_message_id` so backfill and live ingestion do not double-insert the same lifecycle event
- review queue items are keyed by `raw_message_id`

## Logging

The app uses plain timestamped logs through the standard library. For a small deployment this is easier to ship and inspect than a heavier structured logging stack.

## Backups

- back up the PostgreSQL volume on a schedule
- test restore procedures before depending on historical metrics operationally

## Known operational limitations

- deleted Discord messages are tombstoned and routed to review, not automatically rewritten out of history
- ambiguous multi-trade same-symbol updates are intentionally held for manual review
- research mode is supported in the resolver and outcome storage, but the default CLI report remains official
