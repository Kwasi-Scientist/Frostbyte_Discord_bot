"""Optional demo data seeding for local smoke tests."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models.message_payloads import MessagePayload
from app.services.ingestion import IngestionService


def seed_demo_data(session: Session, ingestion_service: IngestionService) -> None:
    """Insert a tiny demo lifecycle for local setup verification."""
    ingestion_service.register_channel(
        session,
        guild_id=1,
        guild_name="Demo Guild",
        channel_id=1001,
        channel_name="demo-analyst",
        analyst_name="Demo Analyst",
        parser_profile="generic",
    )
    timestamps = [
        datetime(2026, 3, 1, 13, 0, tzinfo=timezone.utc),
        datetime(2026, 3, 1, 14, 0, tzinfo=timezone.utc),
        datetime(2026, 3, 1, 15, 0, tzinfo=timezone.utc),
    ]
    ingestion_service.ingest_payload(
        session,
        MessagePayload(
            discord_message_id=5001,
            discord_channel_id=1001,
            discord_guild_id=1,
            discord_author_id=42,
            author_name="Demo Analyst",
            content="$AAPL long 190 stop 186 target 196",
            created_at=timestamps[0],
            edited_at=None,
            jump_url="https://discord.test/messages/5001",
        ),
        source="seed",
    )
    ingestion_service.ingest_payload(
        session,
        MessagePayload(
            discord_message_id=5002,
            discord_channel_id=1001,
            discord_guild_id=1,
            discord_author_id=42,
            author_name="Demo Analyst",
            content="trimmed 50% at 194",
            created_at=timestamps[1],
            edited_at=None,
            jump_url="https://discord.test/messages/5002",
            reply_to_message_id=5001,
        ),
        source="seed",
    )
    ingestion_service.ingest_payload(
        session,
        MessagePayload(
            discord_message_id=5003,
            discord_channel_id=1001,
            discord_guild_id=1,
            discord_author_id=42,
            author_name="Demo Analyst",
            content="all out 198",
            created_at=timestamps[2],
            edited_at=None,
            jump_url="https://discord.test/messages/5003",
            reply_to_message_id=5001,
        ),
        source="seed",
    )
