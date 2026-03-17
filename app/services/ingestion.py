"""Message ingestion service for live events, edits, deletes, and backfills."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import hashlib

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config.settings import AppSettings
from app.db.enums import (
    Direction,
    EventType,
    FillCertainty,
    MessageParseStatus,
    ReportMode,
    ResolutionStatus,
    RevisionKind,
    SignalStatus,
    SizeBasis,
)
from app.db.models import (
    Analyst,
    Channel,
    Guild,
    MessageRevision,
    RawMessage,
    SignalTarget,
    TradeEvent,
    TradeOutcome,
    TradeSignal,
)
from app.models.message_payloads import MessagePayload
from app.parsing.models import ParseResult
from app.parsing.parser import TradeParser
from app.resolution.models import EventSnapshot, SignalSnapshot
from app.resolution.resolver import resolve_trade
from app.services.linking import MessageLinker
from app.services.review import ReviewService


def utcnow() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class IngestionService:
    """Ingest raw messages, keep audit trails, and maintain derived trade state."""

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.parser = TradeParser()
        self.linker = MessageLinker(settings.auto_include_threshold)
        self.review_service = ReviewService()

    def register_channel(
        self,
        session: Session,
        *,
        guild_id: int,
        guild_name: str,
        channel_id: int,
        channel_name: str,
        analyst_name: str,
        parser_profile: str,
    ) -> Channel:
        """Create or update a tracked analyst channel."""
        guild = session.scalar(select(Guild).where(Guild.discord_guild_id == guild_id))
        if guild is None:
            guild = Guild(discord_guild_id=guild_id, guild_name=guild_name)
            session.add(guild)
            session.flush()
        else:
            guild.guild_name = guild_name

        analyst = session.scalar(select(Analyst).where(Analyst.display_name == analyst_name))
        if analyst is None:
            analyst = Analyst(display_name=analyst_name)
            session.add(analyst)
            session.flush()

        channel = session.scalar(select(Channel).where(Channel.discord_channel_id == channel_id))
        if channel is None:
            channel = Channel(
                guild_id=guild.id,
                analyst_id=analyst.id,
                discord_channel_id=channel_id,
                channel_name=channel_name,
                parser_profile=parser_profile,
                ingest_enabled=True,
            )
            session.add(channel)
            session.flush()
            return channel

        channel.guild_id = guild.id
        channel.analyst_id = analyst.id
        channel.channel_name = channel_name
        channel.parser_profile = parser_profile
        channel.ingest_enabled = True
        return channel

    def ingest_payload(self, session: Session, payload: MessagePayload, *, source: str) -> RawMessage:
        """Store one message snapshot and update downstream trade state."""
        channel = session.scalar(select(Channel).where(Channel.discord_channel_id == payload.discord_channel_id))
        if channel is None or not channel.ingest_enabled:
            raise ValueError(f"Channel {payload.discord_channel_id} is not registered for ingestion.")

        raw_message = self._upsert_raw_message(session, channel=channel, payload=payload)

        if payload.is_deleted:
            raw_message.parse_status = MessageParseStatus.IGNORED
            self._queue_delete_review_if_needed(session, raw_message)
            return raw_message

        parsed = self.parser.parse(payload.content, profile_name=channel.parser_profile)
        raw_message.parser_event_type = parsed.event_type.value
        raw_message.parser_confidence = Decimal(str(parsed.parser_confidence))
        raw_message.parser_reasons_json = list(parsed.reasons)

        if parsed.event_type is EventType.COMMENTARY:
            raw_message.parse_status = MessageParseStatus.IGNORED
            return raw_message

        if parsed.review_required:
            raw_message.parse_status = MessageParseStatus.NEEDS_REVIEW
            self.review_service.upsert_queue_item(
                session,
                raw_message_id=raw_message.id,
                trade_signal_id=None,
                reason="; ".join(parsed.reasons) or "Parser requested review.",
                details=self._review_details(parsed, payload),
            )
            return raw_message

        if parsed.event_type is EventType.ENTRY:
            signal = self._upsert_signal_from_entry(session, raw_message=raw_message, channel=channel, parsed=parsed)
            self._sync_targets(session, trade_signal_id=signal.id, parsed=parsed)
            self._upsert_trade_event(
                session,
                trade_signal_id=signal.id,
                raw_message_id=raw_message.id,
                parsed=parsed,
                event_text=payload.content,
                event_ts=payload.created_at,
            )
            raw_message.parse_status = MessageParseStatus.PARSED
            self._recompute_signal_outcome(session, signal.id, mode=ReportMode.OFFICIAL)
            return raw_message

        decision = self.linker.choose_link(
            session,
            channel_id=channel.id,
            analyst_id=channel.analyst_id,
            payload=payload,
            parsed=parsed,
        )
        self.linker.persist_candidates(session, raw_message_id=raw_message.id, decision=decision)
        if decision.requires_review or decision.selected_trade_signal_id is None:
            raw_message.parse_status = MessageParseStatus.NEEDS_REVIEW
            self.review_service.upsert_queue_item(
                session,
                raw_message_id=raw_message.id,
                trade_signal_id=None,
                reason=decision.review_reason or "Link review required.",
                details=self._review_details(parsed, payload),
            )
            return raw_message

        self._upsert_trade_event(
            session,
            trade_signal_id=decision.selected_trade_signal_id,
            raw_message_id=raw_message.id,
            parsed=parsed,
            event_text=payload.content,
            event_ts=payload.created_at,
        )
        raw_message.parse_status = MessageParseStatus.PARSED
        self._recompute_signal_outcome(session, decision.selected_trade_signal_id, mode=ReportMode.OFFICIAL)
        return raw_message

    def _upsert_raw_message(self, session: Session, *, channel: Channel, payload: MessagePayload) -> RawMessage:
        """Keep one mutable snapshot plus an immutable revision log."""
        content_hash = hashlib.sha256(payload.content.encode("utf-8")).hexdigest()
        raw_message = session.scalar(
            select(RawMessage).where(RawMessage.discord_message_id == payload.discord_message_id)
        )
        revision_kind = RevisionKind.CREATE if raw_message is None else RevisionKind.EDIT
        if payload.is_deleted:
            revision_kind = RevisionKind.DELETE

        if raw_message is None:
            raw_message = RawMessage(
                channel_id=channel.id,
                analyst_id=channel.analyst_id,
                discord_message_id=payload.discord_message_id,
                discord_author_id=payload.discord_author_id,
                author_name=payload.author_name,
                posted_at=payload.created_at,
                edited_at=payload.edited_at,
                deleted_at=payload.deleted_at,
                message_url=payload.jump_url,
                content=payload.content,
                embeds_json=payload.embeds,
                attachments_json=payload.attachments,
                reply_to_message_id=payload.reply_to_message_id,
                parser_version=self.settings.parser_version,
                content_hash=content_hash,
                last_ingested_at=utcnow(),
            )
            session.add(raw_message)
            session.flush()
        else:
            raw_message.analyst_id = channel.analyst_id
            raw_message.author_name = payload.author_name
            raw_message.discord_author_id = payload.discord_author_id
            raw_message.edited_at = payload.edited_at
            raw_message.deleted_at = payload.deleted_at
            raw_message.message_url = payload.jump_url
            raw_message.content = payload.content
            raw_message.embeds_json = payload.embeds
            raw_message.attachments_json = payload.attachments
            raw_message.reply_to_message_id = payload.reply_to_message_id
            raw_message.parser_version = self.settings.parser_version
            raw_message.content_hash = content_hash
            raw_message.last_ingested_at = utcnow()

        existing_revision = session.scalar(
            select(MessageRevision).where(
                MessageRevision.raw_message_id == raw_message.id,
                MessageRevision.revision_kind == revision_kind,
                MessageRevision.content_hash == content_hash,
            )
        )
        if existing_revision is None:
            session.add(
                MessageRevision(
                    raw_message_id=raw_message.id,
                    revision_kind=revision_kind,
                    observed_at=payload.deleted_at or payload.edited_at or payload.created_at,
                    content=payload.content,
                    embeds_json=payload.embeds,
                    attachments_json=payload.attachments,
                    content_hash=content_hash,
                )
            )
        return raw_message

    def _upsert_signal_from_entry(
        self,
        session: Session,
        *,
        raw_message: RawMessage,
        channel: Channel,
        parsed: ParseResult,
    ) -> TradeSignal:
        """Create or update the trade signal attached to the entry message."""
        if parsed.symbol is None or parsed.direction is None:
            raise ValueError("Entry messages must have both a symbol and a direction.")

        signal = session.scalar(select(TradeSignal).where(TradeSignal.raw_message_id == raw_message.id))
        if signal is None:
            signal = TradeSignal(
                raw_message_id=raw_message.id,
                analyst_id=channel.analyst_id,
                channel_id=channel.id,
                symbol=parsed.symbol,
                asset_class=parsed.asset_class,
                direction=parsed.direction,
                entry_style=parsed.entry_style,
                entry_price_low=parsed.entry_low,
                entry_price_high=parsed.entry_high,
                stop_price=parsed.stop_price,
                invalidation_text=parsed.invalidation_text,
                thesis=raw_message.content,
                opened_at=raw_message.posted_at,
                status=SignalStatus.OPEN,
                parser_confidence=Decimal(str(parsed.parser_confidence)),
                signal_completeness_tier=parsed.signal_completeness_tier,
                signal_completeness_score=Decimal(str(parsed.signal_completeness_score)),
                manual_review_required=parsed.review_required,
            )
            session.add(signal)
            session.flush()
            return signal

        signal.analyst_id = channel.analyst_id
        signal.symbol = parsed.symbol
        signal.asset_class = parsed.asset_class
        signal.direction = parsed.direction
        signal.entry_style = parsed.entry_style
        signal.entry_price_low = parsed.entry_low
        signal.entry_price_high = parsed.entry_high
        signal.stop_price = parsed.stop_price
        signal.invalidation_text = parsed.invalidation_text
        signal.thesis = raw_message.content
        signal.parser_confidence = Decimal(str(parsed.parser_confidence))
        signal.signal_completeness_tier = parsed.signal_completeness_tier
        signal.signal_completeness_score = Decimal(str(parsed.signal_completeness_score))
        signal.manual_review_required = parsed.review_required
        signal.updated_at = utcnow()
        return signal

    def _sync_targets(self, session: Session, *, trade_signal_id: str, parsed: ParseResult) -> None:
        """Replace entry targets on edited messages without duplicating rows."""
        session.execute(delete(SignalTarget).where(SignalTarget.trade_signal_id == trade_signal_id))
        for target in parsed.targets:
            session.add(
                SignalTarget(
                    trade_signal_id=trade_signal_id,
                    target_order=target.target_order,
                    target_price=target.target_price,
                    exit_fraction=target.exit_fraction,
                    is_final_target=False,
                )
            )

    def _upsert_trade_event(
        self,
        session: Session,
        *,
        trade_signal_id: str,
        raw_message_id: int,
        parsed: ParseResult,
        event_text: str,
        event_ts: datetime,
    ) -> TradeEvent:
        """Keep trade events idempotent across live ingestion and later backfills."""
        event = session.scalar(select(TradeEvent).where(TradeEvent.raw_message_id == raw_message_id))
        event_price = parsed.entry_low if parsed.entry_low == parsed.entry_high else parsed.entry_low
        if event is None:
            event = TradeEvent(
                trade_signal_id=trade_signal_id,
                raw_message_id=raw_message_id,
                event_type=parsed.event_type,
                event_ts=event_ts,
                price=event_price,
                qty_fraction=parsed.qty_fraction,
                size_basis=parsed.size_basis or (SizeBasis.UNKNOWN if parsed.event_type is EventType.ADD else None),
                fill_certainty=parsed.fill_certainty,
                dca_interpretation=parsed.dca_interpretation,
                stop_price=parsed.stop_price,
                target_order=parsed.targets[0].target_order if parsed.targets else None,
                event_text=event_text,
                parser_confidence=Decimal(str(parsed.parser_confidence)),
            )
            session.add(event)
            return event

        event.trade_signal_id = trade_signal_id
        event.event_type = parsed.event_type
        event.event_ts = event_ts
        event.price = event_price
        event.qty_fraction = parsed.qty_fraction
        event.size_basis = parsed.size_basis or (SizeBasis.UNKNOWN if parsed.event_type is EventType.ADD else None)
        event.fill_certainty = parsed.fill_certainty
        event.dca_interpretation = parsed.dca_interpretation
        event.stop_price = parsed.stop_price
        event.target_order = parsed.targets[0].target_order if parsed.targets else None
        event.event_text = event_text
        event.parser_confidence = Decimal(str(parsed.parser_confidence))
        event.updated_at = utcnow()
        return event

    def _queue_delete_review_if_needed(self, session: Session, raw_message: RawMessage) -> None:
        """Deleting an actionable message should never silently rewrite history."""
        linked_event = session.scalar(select(TradeEvent).where(TradeEvent.raw_message_id == raw_message.id))
        linked_signal = session.scalar(select(TradeSignal).where(TradeSignal.raw_message_id == raw_message.id))
        if linked_event is None and linked_signal is None:
            return
        trade_signal_id = linked_signal.id if linked_signal else (linked_event.trade_signal_id if linked_event else None)
        self.review_service.upsert_queue_item(
            session,
            raw_message_id=raw_message.id,
            trade_signal_id=trade_signal_id,
            reason="A previously ingested message was deleted in Discord.",
            details={"discord_message_id": raw_message.discord_message_id, "message_url": raw_message.message_url},
        )

    def _review_details(self, parsed: ParseResult, payload: MessagePayload) -> dict[str, object]:
        """Serialize review-friendly parser and message context."""
        return {
            "discord_message_id": payload.discord_message_id,
            "message_url": payload.jump_url,
            "event_type": parsed.event_type.value,
            "symbol": parsed.symbol,
            "direction": parsed.direction.value if parsed.direction else None,
            "parser_confidence": parsed.parser_confidence,
            "signal_completeness_tier": parsed.signal_completeness_tier.value,
            "reasons": parsed.reasons,
        }

    def _recompute_signal_outcome(self, session: Session, trade_signal_id: str, *, mode: ReportMode) -> None:
        """Rebuild one signal outcome from scratch for a single mode."""
        signal_row = session.scalar(select(TradeSignal).where(TradeSignal.id == trade_signal_id))
        if signal_row is None:
            return

        events = session.scalars(
            select(TradeEvent)
            .where(TradeEvent.trade_signal_id == trade_signal_id)
            .order_by(TradeEvent.event_ts.asc(), TradeEvent.id.asc())
        ).all()
        result = resolve_trade(
            SignalSnapshot(
                trade_signal_id=signal_row.id,
                direction=Direction(signal_row.direction),
                entry_price_low=signal_row.entry_price_low,
                entry_price_high=signal_row.entry_price_high,
                stop_price=signal_row.stop_price,
                opened_at=signal_row.opened_at,
            ),
            [
                EventSnapshot(
                    event_type=EventType(event.event_type),
                    event_ts=event.event_ts,
                    price=event.price,
                    qty_fraction=event.qty_fraction,
                    stop_price=event.stop_price,
                    target_order=event.target_order,
                    fill_certainty=FillCertainty(event.fill_certainty),
                    size_basis=SizeBasis(event.size_basis) if event.size_basis else None,
                )
                for event in events
            ],
            mode=mode,
            equal_lot_fraction=self.settings.research_equal_lot_fraction,
        )

        outcome = session.scalar(
            select(TradeOutcome).where(
                TradeOutcome.trade_signal_id == trade_signal_id,
                TradeOutcome.mode == mode,
            )
        )
        if outcome is None:
            outcome = TradeOutcome(trade_signal_id=trade_signal_id, mode=mode)
            session.add(outcome)

        outcome.resolution_status = result.resolution_status
        outcome.resolved_at = result.resolved_at
        outcome.outcome = result.outcome
        outcome.outcome_certainty_tier = result.outcome_certainty_tier
        outcome.outcome_score = result.outcome_score
        outcome.realized_pnl_units = result.realized_pnl_units
        outcome.realized_r = result.realized_r
        outcome.gross_return_pct = result.gross_return_pct
        outcome.went_breakeven = result.went_breakeven
        outcome.included_in_winrate = result.included_in_winrate
        outcome.exclusion_reason = result.exclusion_reason
        outcome.confidence = result.confidence
        outcome.updated_at = utcnow()

        if result.resolution_status is ResolutionStatus.CLOSED:
            signal_row.status = SignalStatus.CLOSED
        elif result.resolution_status is ResolutionStatus.CANCELLED:
            signal_row.status = SignalStatus.CANCELLED
        else:
            signal_row.status = SignalStatus.OPEN
