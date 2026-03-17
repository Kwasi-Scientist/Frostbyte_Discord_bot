from datetime import datetime, timezone
from decimal import Decimal

from app.db.enums import Direction, EventType, FillCertainty, Outcome, ReportMode
from app.resolution.models import EventSnapshot, SignalSnapshot
from app.resolution.resolver import resolve_trade


def base_signal() -> SignalSnapshot:
    return SignalSnapshot(
        trade_signal_id="sig-1",
        direction=Direction.LONG,
        entry_price_low=Decimal("100"),
        entry_price_high=Decimal("100"),
        stop_price=Decimal("95"),
        opened_at=datetime(2026, 3, 1, tzinfo=timezone.utc),
    )


def test_official_mode_ignores_unknown_size_add() -> None:
    events = [
        EventSnapshot(EventType.ADD, datetime(2026, 3, 1, 1, tzinfo=timezone.utc), Decimal("95"), None, None, None, FillCertainty.CONFIRMED),
        EventSnapshot(EventType.EXIT, datetime(2026, 3, 1, 2, tzinfo=timezone.utc), Decimal("102"), Decimal("1.0"), None, None),
    ]
    result = resolve_trade(base_signal(), events, mode=ReportMode.OFFICIAL)
    assert result.outcome is Outcome.WIN
    assert result.realized_pnl_units == Decimal("2.0")


def test_research_mode_can_assume_equal_lot_add() -> None:
    events = [
        EventSnapshot(EventType.ADD, datetime(2026, 3, 1, 1, tzinfo=timezone.utc), Decimal("95"), None, None, None, FillCertainty.CONFIRMED),
        EventSnapshot(EventType.EXIT, datetime(2026, 3, 1, 2, tzinfo=timezone.utc), Decimal("102"), Decimal("2.0"), None, None),
    ]
    result = resolve_trade(base_signal(), events, mode=ReportMode.RESEARCH, equal_lot_fraction=Decimal("1.0"))
    assert result.outcome is Outcome.WIN
    assert result.realized_pnl_units == Decimal("9.0")
