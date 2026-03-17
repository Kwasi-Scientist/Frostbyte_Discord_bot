"""ORM schema for Discord ingestion, review, and monthly reporting."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.enums import (
    AssetClass,
    DcaInterpretation,
    Direction,
    EntryStyle,
    EventType,
    FillCertainty,
    LinkConfidenceTier,
    MessageParseStatus,
    MetricScope,
    Outcome,
    OutcomeCertaintyTier,
    ReportMode,
    ResolutionStatus,
    ReviewStatus,
    RevisionKind,
    SignalCompletenessTier,
    SignalStatus,
    SizeBasis,
)


def utcnow() -> datetime:
    """Return an aware UTC timestamp for insert and update defaults."""
    return datetime.now(UTC)


class Guild(Base):
    """One Discord server being tracked."""

    __tablename__ = "guilds"

    id: Mapped[int] = mapped_column(primary_key=True)
    discord_guild_id: Mapped[int] = mapped_column(unique=True, index=True)
    guild_name: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Analyst(Base):
    """One analyst or channel owner."""

    __tablename__ = "analysts"

    id: Mapped[int] = mapped_column(primary_key=True)
    display_name: Mapped[str] = mapped_column(String(255), unique=True)
    discord_user_id: Mapped[int | None] = mapped_column(nullable=True, unique=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Channel(Base):
    """Maps an analyst-specific Discord channel to an analyst profile."""

    __tablename__ = "channels"

    id: Mapped[int] = mapped_column(primary_key=True)
    guild_id: Mapped[int] = mapped_column(ForeignKey("guilds.id", ondelete="CASCADE"), index=True)
    analyst_id: Mapped[int | None] = mapped_column(ForeignKey("analysts.id", ondelete="SET NULL"))
    discord_channel_id: Mapped[int] = mapped_column(unique=True, index=True)
    channel_name: Mapped[str] = mapped_column(String(255))
    parser_profile: Mapped[str] = mapped_column(String(64), default="generic")
    ingest_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RawMessage(Base):
    """Current message snapshot plus parser metadata."""

    __tablename__ = "raw_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"), index=True)
    analyst_id: Mapped[int | None] = mapped_column(ForeignKey("analysts.id", ondelete="SET NULL"))
    discord_message_id: Mapped[int] = mapped_column(unique=True, index=True)
    discord_author_id: Mapped[int | None] = mapped_column(nullable=True)
    author_name: Mapped[str] = mapped_column(String(255))
    posted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    message_url: Mapped[str] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text, default="")
    embeds_json: Mapped[list[dict]] = mapped_column(JSON, default=list)
    attachments_json: Mapped[list[dict]] = mapped_column(JSON, default=list)
    reply_to_message_id: Mapped[int | None] = mapped_column(nullable=True, index=True)
    parse_status: Mapped[MessageParseStatus] = mapped_column(String(32), default=MessageParseStatus.PENDING)
    parser_version: Mapped[str] = mapped_column(String(32))
    parser_event_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    parser_confidence: Mapped[Decimal] = mapped_column(Numeric(5, 4), default=Decimal("0"))
    parser_reasons_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    content_hash: Mapped[str] = mapped_column(String(64), index=True)
    last_ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    inserted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    revisions: Mapped[list[MessageRevision]] = relationship(back_populates="raw_message")


class MessageRevision(Base):
    """Immutable audit trail for message creates, edits, and deletes."""

    __tablename__ = "message_revisions"
    __table_args__ = (UniqueConstraint("raw_message_id", "revision_kind", "content_hash"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    raw_message_id: Mapped[int] = mapped_column(ForeignKey("raw_messages.id", ondelete="CASCADE"), index=True)
    revision_kind: Mapped[RevisionKind] = mapped_column(String(16))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    content: Mapped[str] = mapped_column(Text, default="")
    embeds_json: Mapped[list[dict]] = mapped_column(JSON, default=list)
    attachments_json: Mapped[list[dict]] = mapped_column(JSON, default=list)
    content_hash: Mapped[str] = mapped_column(String(64), index=True)

    raw_message: Mapped[RawMessage] = relationship(back_populates="revisions")


class TradeSignal(Base):
    """Canonical trade identity created from an entry message."""

    __tablename__ = "trade_signals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    raw_message_id: Mapped[int] = mapped_column(ForeignKey("raw_messages.id", ondelete="RESTRICT"), unique=True)
    analyst_id: Mapped[int | None] = mapped_column(ForeignKey("analysts.id", ondelete="SET NULL"), index=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id", ondelete="RESTRICT"), index=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    asset_class: Mapped[AssetClass] = mapped_column(String(32), default=AssetClass.EQUITY)
    direction: Mapped[Direction] = mapped_column(String(16))
    entry_style: Mapped[EntryStyle] = mapped_column(String(32), default=EntryStyle.MARKET)
    entry_price_low: Mapped[Decimal | None] = mapped_column(Numeric(18, 8), nullable=True)
    entry_price_high: Mapped[Decimal | None] = mapped_column(Numeric(18, 8), nullable=True)
    stop_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 8), nullable=True)
    invalidation_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    thesis: Mapped[str | None] = mapped_column(Text, nullable=True)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    status: Mapped[SignalStatus] = mapped_column(String(16), default=SignalStatus.OPEN)
    parser_confidence: Mapped[Decimal] = mapped_column(Numeric(5, 4), default=Decimal("0"))
    signal_completeness_tier: Mapped[SignalCompletenessTier] = mapped_column(String(16))
    signal_completeness_score: Mapped[Decimal] = mapped_column(Numeric(5, 4), default=Decimal("0"))
    manual_review_required: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SignalTarget(Base):
    """Entry targets declared on the original alert."""

    __tablename__ = "signal_targets"
    __table_args__ = (UniqueConstraint("trade_signal_id", "target_order"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    trade_signal_id: Mapped[str] = mapped_column(ForeignKey("trade_signals.id", ondelete="CASCADE"), index=True)
    target_order: Mapped[int] = mapped_column(Integer)
    target_price: Mapped[Decimal] = mapped_column(Numeric(18, 8))
    exit_fraction: Mapped[Decimal | None] = mapped_column(Numeric(10, 6), nullable=True)
    is_final_target: Mapped[bool] = mapped_column(Boolean, default=False)


class TradeLink(Base):
    """Candidate and selected links between a follow-up message and a signal."""

    __tablename__ = "trade_links"
    __table_args__ = (UniqueConstraint("raw_message_id", "trade_signal_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    raw_message_id: Mapped[int] = mapped_column(ForeignKey("raw_messages.id", ondelete="CASCADE"), index=True)
    trade_signal_id: Mapped[str] = mapped_column(ForeignKey("trade_signals.id", ondelete="CASCADE"), index=True)
    confidence_tier: Mapped[LinkConfidenceTier] = mapped_column(String(4))
    confidence_score: Mapped[Decimal] = mapped_column(Numeric(5, 4))
    linking_strategy: Mapped[str] = mapped_column(String(64))
    candidate_rank: Mapped[int] = mapped_column(Integer)
    is_selected: Mapped[bool] = mapped_column(Boolean, default=False)
    details_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class TradeEvent(Base):
    """One lifecycle event attached to a trade signal."""

    __tablename__ = "trade_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    trade_signal_id: Mapped[str] = mapped_column(ForeignKey("trade_signals.id", ondelete="CASCADE"), index=True)
    raw_message_id: Mapped[int | None] = mapped_column(
        ForeignKey("raw_messages.id", ondelete="SET NULL"),
        nullable=True,
        unique=True,
    )
    event_type: Mapped[EventType] = mapped_column(String(32))
    event_ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    price: Mapped[Decimal | None] = mapped_column(Numeric(18, 8), nullable=True)
    qty_fraction: Mapped[Decimal | None] = mapped_column(Numeric(10, 6), nullable=True)
    size_basis: Mapped[SizeBasis | None] = mapped_column(String(32), nullable=True)
    fill_certainty: Mapped[FillCertainty] = mapped_column(String(16), default=FillCertainty.CONFIRMED)
    dca_interpretation: Mapped[DcaInterpretation] = mapped_column(String(32), default=DcaInterpretation.NOT_APPLICABLE)
    stop_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 8), nullable=True)
    target_order: Mapped[int | None] = mapped_column(Integer, nullable=True)
    event_text: Mapped[str] = mapped_column(Text, default="")
    parser_confidence: Mapped[Decimal] = mapped_column(Numeric(5, 4), default=Decimal("0"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class TradeOutcome(Base):
    """Resolved trade outcome for either official or research mode."""

    __tablename__ = "trade_outcomes"
    __table_args__ = (UniqueConstraint("trade_signal_id", "mode"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    trade_signal_id: Mapped[str] = mapped_column(ForeignKey("trade_signals.id", ondelete="CASCADE"), index=True)
    mode: Mapped[ReportMode] = mapped_column(String(16), default=ReportMode.OFFICIAL)
    resolution_status: Mapped[ResolutionStatus] = mapped_column(String(16))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    outcome: Mapped[Outcome] = mapped_column(String(16))
    outcome_certainty_tier: Mapped[OutcomeCertaintyTier] = mapped_column(String(4))
    outcome_score: Mapped[Decimal] = mapped_column(Numeric(5, 4), default=Decimal("0"))
    realized_pnl_units: Mapped[Decimal | None] = mapped_column(Numeric(18, 8), nullable=True)
    realized_r: Mapped[Decimal | None] = mapped_column(Numeric(18, 8), nullable=True)
    gross_return_pct: Mapped[Decimal | None] = mapped_column(Numeric(18, 8), nullable=True)
    went_breakeven: Mapped[bool] = mapped_column(Boolean, default=False)
    included_in_winrate: Mapped[bool] = mapped_column(Boolean, default=False)
    exclusion_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[Decimal] = mapped_column(Numeric(5, 4), default=Decimal("0"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ReviewQueueItem(Base):
    """Work queue for low-confidence or ambiguous messages."""

    __tablename__ = "review_queue"

    id: Mapped[int] = mapped_column(primary_key=True)
    raw_message_id: Mapped[int] = mapped_column(
        ForeignKey("raw_messages.id", ondelete="CASCADE"),
        index=True,
        unique=True,
    )
    trade_signal_id: Mapped[str | None] = mapped_column(
        ForeignKey("trade_signals.id", ondelete="SET NULL"),
        nullable=True,
    )
    reason: Mapped[str] = mapped_column(Text)
    details_json: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[ReviewStatus] = mapped_column(String(16), default=ReviewStatus.QUEUED, index=True)
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MonthlyMetric(Base):
    """Cached monthly report rows refreshed by the report command or Airflow."""

    __tablename__ = "monthly_metrics"
    __table_args__ = (UniqueConstraint("month_bucket", "mode", "scope_type", "scope_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    month_bucket: Mapped[date] = mapped_column(Date, index=True)
    mode: Mapped[ReportMode] = mapped_column(String(16), index=True)
    scope_type: Mapped[MetricScope] = mapped_column(String(16))
    scope_id: Mapped[int] = mapped_column(Integer)
    scope_name: Mapped[str] = mapped_column(String(255))
    wins: Mapped[int] = mapped_column(Integer, default=0)
    losses: Mapped[int] = mapped_column(Integer, default=0)
    breakevens: Mapped[int] = mapped_column(Integer, default=0)
    open_trades: Mapped[int] = mapped_column(Integer, default=0)
    ambiguous: Mapped[int] = mapped_column(Integer, default=0)
    cancelled: Mapped[int] = mapped_column(Integer, default=0)
    win_rate_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    refreshed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
