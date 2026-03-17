# Architecture

The repository uses a simple event-sourced model:

- `raw_messages` stores the current Discord message snapshot.
- `message_revisions` stores immutable create, edit, and delete observations.
- `trade_signals` stores the canonical entry alert.
- `trade_events` stores lifecycle updates such as adds, trims, exits, stops, and cancels.
- `trade_links` stores candidate and selected follow-up links with confidence tiers.
- `trade_outcomes` stores resolved outcomes separately for `official` and `research` mode.
- `monthly_metrics` stores cached monthly report rows for analysts and the pooled server book.

The runtime is split into a few small layers:

- `app.bot` contains the live listener and one-shot backfill client.
- `app.parsing` contains the conservative rule-based parser plus analyst profiles.
- `app.services.ingestion` owns idempotent storage, linkage, review queue routing, and outcome recompute.
- `app.resolution` owns official and research outcome math.
- `app.services.reporting` owns monthly aggregation and cached reporting rows.

Design choices:

- SQLAlchemy 2.x plus Alembic was chosen over direct `asyncpg` because schema evolution, explicit models, and a shared DB layer matter more than shaving a little abstraction.
- The query strategy is intentionally hybrid and boring: ORM for write paths and entity integrity, Python aggregation for small monthly reports, and no heavy caching layer beyond a refreshed table.
- Monthly metrics are cached, not materialized views, because they are easy to refresh from the event stream and easy to inspect operationally.
