"""discord.py clients for live ingestion and one-shot backfills."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from typing import Any, cast

import discord
from discord.ext import commands

from app.config.settings import AppSettings
from app.db.session import session_scope
from app.models.message_payloads import MessagePayload
from app.services.ingestion import IngestionService

LOGGER = logging.getLogger(__name__)


def serialize_embeds(message: discord.Message) -> list[dict[str, Any]]:
    """Convert embeds into JSON-safe dictionaries."""
    return [cast(dict[str, Any], embed.to_dict()) for embed in message.embeds]


def serialize_attachments(message: discord.Message) -> list[dict[str, Any]]:
    """Capture attachment metadata for manual review."""
    payloads: list[dict] = []
    for attachment in message.attachments:
        payloads.append(
            {
                "id": attachment.id,
                "filename": attachment.filename,
                "url": attachment.url,
                "content_type": attachment.content_type,
                "size": attachment.size,
            }
        )
    return payloads


def message_to_payload(message: discord.Message) -> MessagePayload:
    """Normalize a discord.py message into the ingestion payload shape."""
    assert message.guild is not None
    return MessagePayload(
        discord_message_id=message.id,
        discord_channel_id=message.channel.id,
        discord_guild_id=message.guild.id,
        discord_author_id=message.author.id if message.author else None,
        author_name=str(message.author),
        content=message.content or "",
        created_at=message.created_at,
        edited_at=message.edited_at,
        jump_url=message.jump_url,
        reply_to_message_id=(
            message.reference.message_id if message.reference and message.reference.message_id else None
        ),
        embeds=serialize_embeds(message),
        attachments=serialize_attachments(message),
    )


class IcebergDiscordBot(commands.Bot):
    """Always-on bot that ingests new messages, edits, and deletes."""

    def __init__(self, settings: AppSettings) -> None:
        intents = discord.Intents.default()
        intents.guilds = True
        intents.messages = True
        intents.message_content = True
        super().__init__(command_prefix="!", intents=intents)
        self.settings = settings
        self.ingestion_service = IngestionService(settings)

    async def on_ready(self) -> None:
        LOGGER.info("Bot connected as %s", self.user)

    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or message.guild is None:
            return
        await asyncio.to_thread(self._ingest, message_to_payload(message), "live")

    async def on_message_edit(self, before: discord.Message, after: discord.Message) -> None:
        if after.author.bot or after.guild is None:
            return
        await asyncio.to_thread(self._ingest, message_to_payload(after), "edit")

    async def on_raw_message_delete(self, payload: discord.RawMessageDeleteEvent) -> None:
        if payload.guild_id is None:
            return
        tombstone = MessagePayload(
            discord_message_id=payload.message_id,
            discord_channel_id=payload.channel_id,
            discord_guild_id=payload.guild_id,
            discord_author_id=None,
            author_name="deleted-message",
            content="",
            created_at=datetime.now(UTC),
            edited_at=None,
            jump_url=f"https://discord.com/channels/{payload.guild_id}/{payload.channel_id}/{payload.message_id}",
            deleted_at=datetime.now(UTC),
        )
        await asyncio.to_thread(self._ingest, tombstone, "delete")

    def _ingest(self, payload: MessagePayload, source: str) -> None:
        try:
            with session_scope(self.settings) as session:
                self.ingestion_service.ingest_payload(session, payload, source=source)
        except ValueError:
            LOGGER.debug("Skipping unregistered channel message %s", payload.discord_channel_id)
        except Exception:
            LOGGER.exception("Failed to ingest message %s", payload.discord_message_id)


class BackfillClient(discord.Client):
    """One-shot backfill client used by the CLI."""

    def __init__(self, settings: AppSettings, *, channel_id: int, limit: int) -> None:
        intents = discord.Intents.default()
        intents.guilds = True
        intents.messages = True
        intents.message_content = True
        super().__init__(intents=intents)
        self.settings = settings
        self.channel_id = channel_id
        self.limit = limit
        self.ingestion_service = IngestionService(settings)

    async def on_ready(self) -> None:
        LOGGER.info("Backfill client logged in as %s", self.user)
        channel = self.get_channel(self.channel_id) or await self.fetch_channel(self.channel_id)
        if not isinstance(channel, discord.TextChannel):
            raise RuntimeError(f"Channel {self.channel_id} is not a text channel.")

        count = 0
        async for message in channel.history(limit=self.limit, oldest_first=True):
            if message.author.bot:
                continue
            await asyncio.to_thread(self._ingest, message_to_payload(message))
            count += 1

        LOGGER.info("Backfilled %s messages from channel %s", count, self.channel_id)
        await self.close()

    def _ingest(self, payload: MessagePayload) -> None:
        with session_scope(self.settings) as session:
            self.ingestion_service.ingest_payload(session, payload, source="backfill")
