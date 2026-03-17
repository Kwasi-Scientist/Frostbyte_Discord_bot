"""Environment-backed application settings."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import os
from pathlib import Path

from dotenv import load_dotenv


class SettingsError(RuntimeError):
    """Raised when required configuration is missing or malformed."""


@dataclass(frozen=True)
class AppSettings:
    """Validated runtime configuration."""

    database_url: str
    discord_token: str | None
    discord_guild_id: int | None
    log_level: str
    parser_version: str
    default_parser_profile: str
    research_equal_lot_fraction: Decimal
    auto_include_threshold: float
    review_threshold: float

    @property
    def sync_database_url(self) -> str:
        """Return a SQLAlchemy-friendly synchronous PostgreSQL URL."""
        if self.database_url.startswith("postgresql+psycopg://"):
            return self.database_url
        if self.database_url.startswith("postgres://"):
            return self.database_url.replace("postgres://", "postgresql+psycopg://", 1)
        if self.database_url.startswith("postgresql://"):
            return self.database_url.replace("postgresql://", "postgresql+psycopg://", 1)
        return self.database_url


def _require_env(name: str, *, allow_blank: bool = False) -> str:
    value = os.getenv(name)
    if value is None or (not allow_blank and not value.strip()):
        raise SettingsError(f"Missing required environment variable: {name}")
    return value.strip()


def _optional_int(name: str) -> int | None:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return None
    try:
        return int(raw)
    except ValueError as exc:
        raise SettingsError(f"{name} must be an integer.") from exc


def load_settings(*, require_discord: bool) -> AppSettings:
    """
    Load and validate runtime settings.

    `require_discord` is False for pure database/reporting commands so local
    reporting can run without insisting on Discord credentials.
    """

    env_path = Path(".env")
    if env_path.exists():
        load_dotenv(env_path)

    database_url = _require_env("DATABASE_URL")
    discord_token = os.getenv("DISCORD_TOKEN")
    discord_guild_id = _optional_int("DISCORD_GUILD_ID")

    if require_discord:
        if not discord_token:
            raise SettingsError("DISCORD_TOKEN is required for Discord bot commands.")
        if discord_guild_id is None:
            raise SettingsError("DISCORD_GUILD_ID is required for Discord bot commands.")
        normalized_token = discord_token.strip().strip("\"").strip("'")
        if normalized_token in {"replace_me", "your_discord_bot_token_here", "DISCORD_TOKEN"}:
            raise SettingsError("DISCORD_TOKEN in .env still looks like a placeholder. Set it to your real bot token.")
        discord_token = normalized_token

    return AppSettings(
        database_url=database_url,
        discord_token=discord_token,
        discord_guild_id=discord_guild_id,
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
        parser_version=os.getenv("PARSER_VERSION", "v3.0.0"),
        default_parser_profile=os.getenv("DEFAULT_PARSER_PROFILE", "generic"),
        research_equal_lot_fraction=Decimal(os.getenv("RESEARCH_EQUAL_LOT_FRACTION", "1.0")),
        auto_include_threshold=float(os.getenv("AUTO_INCLUDE_THRESHOLD", "0.85")),
        review_threshold=float(os.getenv("REVIEW_THRESHOLD", "0.65")),
    )
