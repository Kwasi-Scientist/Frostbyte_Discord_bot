"""Official and research trade outcome resolver."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from decimal import Decimal

from app.db.enums import (
    Direction,
    EventType,
    FillCertainty,
    Outcome,
    OutcomeCertaintyTier,
    ReportMode,
    ResolutionStatus,
)
from app.resolution.models import EventSnapshot, SignalSnapshot

TOLERANCE = Decimal("0.000001")


def midpoint(low: Decimal | None, high: Decimal | None) -> Decimal | None:
    """Represent an entry zone with its midpoint."""
    if low is None and high is None:
        return None
    if low is not None and high is not None:
        return (low + high) / Decimal("2")
    return low if low is not None else high


def direction_sign(direction: Direction) -> Decimal:
    """Map long to +1 and short to -1 for PnL math."""
    return Decimal("1") if direction is Direction.LONG else Decimal("-1")


@dataclass(slots=True)
class ResolutionResult:
    """Resolver output stored in `trade_outcomes` and monthly reports."""

    resolution_status: ResolutionStatus
    outcome: Outcome
    resolved_at: datetime | None
    outcome_certainty_tier: OutcomeCertaintyTier
    outcome_score: Decimal
    realized_pnl_units: Decimal | None
    realized_r: Decimal | None
    gross_return_pct: Decimal | None
    went_breakeven: bool
    included_in_winrate: bool
    exclusion_reason: str | None
    confidence: Decimal

    def to_dict(self) -> dict[str, object]:
        """Return a serializable mapping for repository upserts."""
        return asdict(self)


def classify_outcome(realized_pnl_units: Decimal) -> Outcome:
    """Convert net realized PnL into WIN, LOSS, or BREAKEVEN."""
    if abs(realized_pnl_units) <= TOLERANCE:
        return Outcome.BREAKEVEN
    return Outcome.WIN if realized_pnl_units > 0 else Outcome.LOSS


def resolve_trade(
    signal: SignalSnapshot,
    events: list[EventSnapshot],
    *,
    mode: ReportMode,
    equal_lot_fraction: Decimal = Decimal("1.0"),
) -> ResolutionResult:
    """
    Resolve a trade from its event history.

    Official mode stays conservative around unknown sizes and hypothetical DCA.
    Research mode may assume equal-lot sizing for missing add sizes.
    """

    entry_price = midpoint(signal.entry_price_low, signal.entry_price_high)
    if entry_price is None:
        return ResolutionResult(
            resolution_status=ResolutionStatus.AMBIGUOUS,
            outcome=Outcome.AMBIGUOUS,
            resolved_at=None,
            outcome_certainty_tier=OutcomeCertaintyTier.O4,
            outcome_score=Decimal("0.20"),
            realized_pnl_units=None,
            realized_r=None,
            gross_return_pct=None,
            went_breakeven=False,
            included_in_winrate=False,
            exclusion_reason="No usable entry price on signal.",
            confidence=Decimal("0.30"),
        )

    current_stop = signal.stop_price
    side = direction_sign(signal.direction)
    qty_open = Decimal("1.0")
    avg_entry = entry_price
    realized_pnl_units = Decimal("0")
    went_breakeven = False
    resolved_at: datetime | None = None
    inferred_usage = False
    partial_lifecycle = False

    for event in sorted(events, key=lambda item: item.event_ts):
        if event.event_type is EventType.ENTRY:
            continue

        if event.event_type is EventType.ADD:
            if mode is ReportMode.OFFICIAL and event.fill_certainty is not FillCertainty.CONFIRMED:
                partial_lifecycle = True
                continue

            add_qty = event.qty_fraction
            if add_qty is None:
                if mode is ReportMode.OFFICIAL:
                    partial_lifecycle = True
                    continue
                inferred_usage = True
                add_qty = equal_lot_fraction

            add_price = event.price if event.price is not None else avg_entry
            new_total = qty_open + add_qty
            avg_entry = ((avg_entry * qty_open) + (add_price * add_qty)) / new_total
            qty_open = new_total
            continue

        if event.event_type in {EventType.TRIM, EventType.TARGET_HIT, EventType.EXIT}:
            if event.event_type is EventType.EXIT:
                exit_qty = event.qty_fraction if event.qty_fraction is not None else qty_open
            else:
                if event.qty_fraction is None:
                    if mode is ReportMode.OFFICIAL:
                        partial_lifecycle = True
                        continue
                    inferred_usage = True
                    exit_qty = qty_open * Decimal("0.5")
                else:
                    exit_qty = event.qty_fraction

            exit_qty = min(exit_qty, qty_open)
            exit_price = event.price if event.price is not None else avg_entry
            realized_pnl_units += side * (exit_price - avg_entry) * exit_qty
            qty_open -= exit_qty
            if Decimal("0") < qty_open < Decimal("1.0"):
                partial_lifecycle = True
            if qty_open <= TOLERANCE:
                qty_open = Decimal("0")
                resolved_at = event.event_ts
            continue

        if event.event_type is EventType.STOP_MOVE:
            if event.stop_price is not None:
                current_stop = event.stop_price
                if abs(current_stop - avg_entry) <= TOLERANCE:
                    went_breakeven = True
            continue

        if event.event_type is EventType.BREAKEVEN_EXIT:
            qty_open = Decimal("0")
            went_breakeven = True
            resolved_at = event.event_ts
            continue

        if event.event_type is EventType.STOP_HIT:
            stop_exec = event.price if event.price is not None else current_stop
            if stop_exec is None:
                return ResolutionResult(
                    resolution_status=ResolutionStatus.AMBIGUOUS,
                    outcome=Outcome.AMBIGUOUS,
                    resolved_at=None,
                    outcome_certainty_tier=OutcomeCertaintyTier.O4,
                    outcome_score=Decimal("0.20"),
                    realized_pnl_units=None,
                    realized_r=None,
                    gross_return_pct=None,
                    went_breakeven=went_breakeven,
                    included_in_winrate=False,
                    exclusion_reason="STOP_HIT without a usable stop price.",
                    confidence=Decimal("0.40"),
                )
            realized_pnl_units += side * (stop_exec - avg_entry) * qty_open
            qty_open = Decimal("0")
            resolved_at = event.event_ts
            continue

        if event.event_type is EventType.CANCEL and qty_open == Decimal("1.0") and realized_pnl_units == Decimal("0"):
            return ResolutionResult(
                resolution_status=ResolutionStatus.CANCELLED,
                outcome=Outcome.CANCELLED,
                resolved_at=event.event_ts,
                outcome_certainty_tier=OutcomeCertaintyTier.O1,
                outcome_score=Decimal("1.00"),
                realized_pnl_units=Decimal("0"),
                realized_r=None,
                gross_return_pct=Decimal("0"),
                went_breakeven=False,
                included_in_winrate=False,
                exclusion_reason="Signal cancelled before meaningful resolution.",
                confidence=Decimal("0.95"),
            )

    if qty_open > TOLERANCE:
        certainty = OutcomeCertaintyTier.O3 if partial_lifecycle or inferred_usage else OutcomeCertaintyTier.O2
        score = Decimal("0.55") if certainty is OutcomeCertaintyTier.O3 else Decimal("0.85")
        return ResolutionResult(
            resolution_status=ResolutionStatus.OPEN,
            outcome=Outcome.OPEN,
            resolved_at=None,
            outcome_certainty_tier=certainty,
            outcome_score=score,
            realized_pnl_units=realized_pnl_units,
            realized_r=None,
            gross_return_pct=None,
            went_breakeven=went_breakeven,
            included_in_winrate=False,
            exclusion_reason="Trade remains open or unresolved.",
            confidence=score,
        )

    realized_r = None
    if signal.stop_price is not None:
        initial_risk = abs(entry_price - signal.stop_price)
        if initial_risk > TOLERANCE:
            realized_r = realized_pnl_units / initial_risk

    gross_return_pct = None
    if abs(entry_price) > TOLERANCE:
        gross_return_pct = (realized_pnl_units / entry_price) * Decimal("100")

    certainty = OutcomeCertaintyTier.O1
    score = Decimal("1.00")
    if inferred_usage:
        certainty = OutcomeCertaintyTier.O2
        score = Decimal("0.85")
    elif partial_lifecycle:
        certainty = OutcomeCertaintyTier.O3
        score = Decimal("0.55")

    outcome = classify_outcome(realized_pnl_units)
    return ResolutionResult(
        resolution_status=ResolutionStatus.CLOSED,
        outcome=outcome,
        resolved_at=resolved_at,
        outcome_certainty_tier=certainty,
        outcome_score=score,
        realized_pnl_units=realized_pnl_units,
        realized_r=realized_r,
        gross_return_pct=gross_return_pct,
        went_breakeven=went_breakeven,
        included_in_winrate=outcome in {Outcome.WIN, Outcome.LOSS},
        exclusion_reason=None if outcome in {Outcome.WIN, Outcome.LOSS} else "Breakeven excluded from denominator.",
        confidence=score,
    )
