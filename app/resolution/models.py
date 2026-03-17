"""Resolver input models."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from app.db.enums import Direction, EventType, FillCertainty, SizeBasis


@dataclass(slots=True)
class SignalSnapshot:
    """Trade signal state needed by the resolver."""

    trade_signal_id: str
    direction: Direction
    entry_price_low: Decimal | None
    entry_price_high: Decimal | None
    stop_price: Decimal | None
    opened_at: datetime


@dataclass(slots=True)
class EventSnapshot:
    """One event in a signal's lifecycle."""

    event_type: EventType
    event_ts: datetime
    price: Decimal | None
    qty_fraction: Decimal | None
    stop_price: Decimal | None
    target_order: int | None
    fill_certainty: FillCertainty = FillCertainty.CONFIRMED
    size_basis: SizeBasis | None = None
