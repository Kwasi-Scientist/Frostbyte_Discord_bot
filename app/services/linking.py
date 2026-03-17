"""Conservative message-to-trade linking with scored candidates."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import re

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.db.enums import LinkConfidenceTier, SignalStatus
from app.db.models import RawMessage, TradeEvent, TradeLink, TradeSignal
from app.models.message_payloads import MessagePayload
from app.parsing.models import ParseResult


@dataclass(slots=True)
class LinkCandidate:
    """A scored candidate link between a message and an open trade."""

    trade_signal_id: str
    confidence_tier: LinkConfidenceTier
    confidence_score: Decimal
    strategy: str
    details: dict[str, object]


@dataclass(slots=True)
class LinkDecision:
    """Selected link plus the candidate set used for review/audit."""

    selected_trade_signal_id: str | None
    candidates: list[LinkCandidate]
    requires_review: bool
    review_reason: str | None


MESSAGE_ID_PATTERN = re.compile(r"(?:discord\.com/channels/\d+/\d+/|message\s+#?)(\d{8,20})")
TIER_SCORE = {
    LinkConfidenceTier.L1: Decimal("1.00"),
    LinkConfidenceTier.L2: Decimal("0.90"),
    LinkConfidenceTier.L3: Decimal("0.70"),
    LinkConfidenceTier.L4: Decimal("0.30"),
}


class MessageLinker:
    """Build candidate links and only auto-select strong, unique matches."""

    def __init__(self, auto_include_threshold: float) -> None:
        self.auto_include_threshold = Decimal(str(auto_include_threshold))

    def choose_link(
        self,
        session: Session,
        *,
        channel_id: int,
        analyst_id: int | None,
        payload: MessagePayload,
        parsed: ParseResult,
    ) -> LinkDecision:
        """Return the best safe link candidate, or force manual review."""
        candidates_by_signal: dict[str, LinkCandidate] = {}

        def add_candidate(candidate: LinkCandidate) -> None:
            existing = candidates_by_signal.get(candidate.trade_signal_id)
            if existing is None or existing.confidence_score < candidate.confidence_score:
                candidates_by_signal[candidate.trade_signal_id] = candidate

        reply_candidate = self._find_reply_candidate(session, payload.reply_to_message_id)
        if reply_candidate:
            add_candidate(reply_candidate)

        for explicit_message_id in self._extract_referenced_message_ids(payload.content):
            candidate = self._find_reply_candidate(session, explicit_message_id)
            if candidate:
                add_candidate(candidate)

        for candidate in self._find_symbol_candidates(
            session,
            channel_id=channel_id,
            analyst_id=analyst_id,
            symbol=parsed.symbol,
        ):
            add_candidate(candidate)

        if analyst_id is not None:
            fallback_candidate = self._find_recent_unique_candidate(
                session,
                channel_id=channel_id,
                analyst_id=analyst_id,
            )
            if fallback_candidate:
                add_candidate(fallback_candidate)

        candidates = sorted(
            candidates_by_signal.values(),
            key=lambda item: (item.confidence_score, item.strategy),
            reverse=True,
        )
        if not candidates:
            return LinkDecision(
                selected_trade_signal_id=None,
                candidates=[],
                requires_review=True,
                review_reason="No open candidate matched the message.",
            )

        best = candidates[0]
        second = candidates[1] if len(candidates) > 1 else None
        too_close = second is not None and (best.confidence_score - second.confidence_score) < Decimal("0.10")
        if best.confidence_score < self.auto_include_threshold or too_close:
            return LinkDecision(
                selected_trade_signal_id=None,
                candidates=candidates,
                requires_review=True,
                review_reason="Link candidates were low-confidence or not unique enough.",
            )
        return LinkDecision(
            selected_trade_signal_id=best.trade_signal_id,
            candidates=candidates,
            requires_review=False,
            review_reason=None,
        )

    def persist_candidates(self, session: Session, *, raw_message_id: int, decision: LinkDecision) -> None:
        """Store candidate links so manual review can inspect the reasoning."""
        existing = session.scalars(select(TradeLink).where(TradeLink.raw_message_id == raw_message_id)).all()
        for row in existing:
            session.delete(row)
        session.flush()

        for rank, candidate in enumerate(decision.candidates, start=1):
            session.add(
                TradeLink(
                    raw_message_id=raw_message_id,
                    trade_signal_id=candidate.trade_signal_id,
                    confidence_tier=candidate.confidence_tier,
                    confidence_score=candidate.confidence_score,
                    linking_strategy=candidate.strategy,
                    candidate_rank=rank,
                    is_selected=candidate.trade_signal_id == decision.selected_trade_signal_id,
                    details_json=candidate.details,
                )
            )

    def _find_reply_candidate(self, session: Session, reply_to_message_id: int | None) -> LinkCandidate | None:
        if reply_to_message_id is None:
            return None

        entry_stmt = (
            select(TradeSignal.id)
            .join(RawMessage, RawMessage.id == TradeSignal.raw_message_id)
            .where(RawMessage.discord_message_id == reply_to_message_id)
        )
        signal_id = session.scalar(entry_stmt)
        if signal_id:
            return LinkCandidate(
                trade_signal_id=signal_id,
                confidence_tier=LinkConfidenceTier.L1,
                confidence_score=TIER_SCORE[LinkConfidenceTier.L1],
                strategy="direct_reply_to_entry",
                details={"reply_to_message_id": reply_to_message_id},
            )

        event_stmt = (
            select(TradeEvent.trade_signal_id)
            .join(RawMessage, RawMessage.id == TradeEvent.raw_message_id)
            .where(RawMessage.discord_message_id == reply_to_message_id)
        )
        signal_id = session.scalar(event_stmt)
        if signal_id:
            return LinkCandidate(
                trade_signal_id=signal_id,
                confidence_tier=LinkConfidenceTier.L1,
                confidence_score=Decimal("0.98"),
                strategy="reply_to_follow_up",
                details={"reply_to_message_id": reply_to_message_id},
            )
        return None

    def _find_symbol_candidates(
        self,
        session: Session,
        *,
        channel_id: int,
        analyst_id: int | None,
        symbol: str | None,
    ) -> list[LinkCandidate]:
        if symbol is None:
            return []
        stmt = select(TradeSignal).where(
            TradeSignal.channel_id == channel_id,
            TradeSignal.symbol == symbol,
            TradeSignal.status == SignalStatus.OPEN,
        )
        if analyst_id is not None:
            stmt = stmt.where(or_(TradeSignal.analyst_id == analyst_id, TradeSignal.analyst_id.is_(None)))
        rows = session.scalars(stmt.order_by(TradeSignal.opened_at.desc()).limit(3)).all()
        if len(rows) == 1:
            return [
                LinkCandidate(
                    trade_signal_id=rows[0].id,
                    confidence_tier=LinkConfidenceTier.L2,
                    confidence_score=TIER_SCORE[LinkConfidenceTier.L2],
                    strategy="unique_open_symbol",
                    details={"symbol": symbol},
                )
            ]
        candidates: list[LinkCandidate] = []
        for offset, row in enumerate(rows):
            score = Decimal("0.74") - (Decimal("0.03") * offset)
            candidates.append(
                LinkCandidate(
                    trade_signal_id=row.id,
                    confidence_tier=LinkConfidenceTier.L3,
                    confidence_score=score,
                    strategy="multi_open_symbol_candidate",
                    details={"symbol": symbol, "candidate_offset": offset},
                )
            )
        return candidates

    def _find_recent_unique_candidate(
        self,
        session: Session,
        *,
        channel_id: int,
        analyst_id: int,
    ) -> LinkCandidate | None:
        stmt = (
            select(TradeSignal)
            .where(
                TradeSignal.channel_id == channel_id,
                TradeSignal.analyst_id == analyst_id,
                TradeSignal.status == SignalStatus.OPEN,
            )
            .order_by(TradeSignal.opened_at.desc())
            .limit(2)
        )
        rows = session.scalars(stmt).all()
        if len(rows) != 1:
            return None
        return LinkCandidate(
            trade_signal_id=rows[0].id,
            confidence_tier=LinkConfidenceTier.L3,
            confidence_score=TIER_SCORE[LinkConfidenceTier.L3],
            strategy="single_recent_open_trade",
            details={"analyst_id": analyst_id},
        )

    def _extract_referenced_message_ids(self, text: str) -> list[int]:
        return [int(match) for match in MESSAGE_ID_PATTERN.findall(text)]
