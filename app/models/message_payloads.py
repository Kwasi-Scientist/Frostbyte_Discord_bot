"""Discord message payloads decoupled from discord.py objects."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(slots=True)
class MessagePayload:
    """Normalized Discord message used by ingestion and backfill services."""

    discord_message_id: int
    discord_channel_id: int
    discord_guild_id: int
    discord_author_id: int | None
    author_name: str
    content: str
    created_at: datetime
    edited_at: datetime | None
    jump_url: str
    reply_to_message_id: int | None = None
    embeds: list[dict[str, Any]] = field(default_factory=list)
    attachments: list[dict[str, Any]] = field(default_factory=list)
    deleted_at: datetime | None = None

    @property
    def is_deleted(self) -> bool:
        """Return True when this payload represents a delete/tombstone event."""
        return self.deleted_at is not None
