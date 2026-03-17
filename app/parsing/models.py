"""Parser result models."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from app.db.enums import (
    AssetClass,
    DcaInterpretation,
    Direction,
    EntryStyle,
    EventType,
    FillCertainty,
    SignalCompletenessTier,
    SizeBasis,
)


@dataclass(slots=True)
class ParsedTarget:
    """One target extracted from a message."""

    target_order: int
    target_price: Decimal
    exit_fraction: Decimal | None = None


@dataclass(slots=True)
class ParseResult:
    """Structured parser output used by ingestion and review logic."""

    event_type: EventType
    symbol: str | None = None
    asset_class: AssetClass = AssetClass.EQUITY
    direction: Direction | None = None
    entry_style: EntryStyle = EntryStyle.MARKET
    entry_low: Decimal | None = None
    entry_high: Decimal | None = None
    stop_price: Decimal | None = None
    invalidation_text: str | None = None
    targets: list[ParsedTarget] = field(default_factory=list)
    qty_fraction: Decimal | None = None
    fill_certainty: FillCertainty = FillCertainty.CONFIRMED
    size_basis: SizeBasis | None = None
    dca_interpretation: DcaInterpretation = DcaInterpretation.NOT_APPLICABLE
    parser_confidence: float = 0.0
    signal_completeness_tier: SignalCompletenessTier = SignalCompletenessTier.DUST
    signal_completeness_score: float = 0.0
    review_required: bool = False
    reasons: list[str] = field(default_factory=list)
    profile_used: str = "generic"
