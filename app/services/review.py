"""Manual review queue helpers."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.enums import ReviewStatus
from app.db.models import ReviewQueueItem


class ReviewService:
    """Create, inspect, and resolve review queue entries."""

    def upsert_queue_item(
        self,
        session: Session,
        *,
        raw_message_id: int,
        trade_signal_id: str | None,
        reason: str,
        details: dict[str, object],
    ) -> None:
        """Keep a single live review record per raw message."""
        item = session.scalar(select(ReviewQueueItem).where(ReviewQueueItem.raw_message_id == raw_message_id))
        if item is None:
            session.add(
                ReviewQueueItem(
                    raw_message_id=raw_message_id,
                    trade_signal_id=trade_signal_id,
                    reason=reason,
                    details_json=details,
                    status=ReviewStatus.QUEUED,
                )
            )
            return

        item.trade_signal_id = trade_signal_id
        item.reason = reason
        item.details_json = details
        item.status = ReviewStatus.QUEUED
        item.resolution_note = None
        item.resolved_at = None

    def list_queue(self, session: Session, *, limit: int = 25) -> list[ReviewQueueItem]:
        """Return queued review items in FIFO order."""
        stmt = (
            select(ReviewQueueItem)
            .where(ReviewQueueItem.status == ReviewStatus.QUEUED)
            .order_by(ReviewQueueItem.created_at.asc())
            .limit(limit)
        )
        return list(session.scalars(stmt).all())

    def resolve_item(
        self,
        session: Session,
        *,
        review_id: int,
        status: ReviewStatus,
        note: str,
        trade_signal_id: str | None,
    ) -> ReviewQueueItem:
        """Resolve a review queue item with an operator note."""
        item = session.scalar(select(ReviewQueueItem).where(ReviewQueueItem.id == review_id))
        if item is None:
            raise ValueError(f"Review item {review_id} was not found.")
        item.status = status
        item.resolution_note = note
        item.trade_signal_id = trade_signal_id
        item.resolved_at = datetime.now(timezone.utc)
        return item
