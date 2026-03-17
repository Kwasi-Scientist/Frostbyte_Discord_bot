from app.db.enums import DcaInterpretation, EventType, SignalCompletenessTier
from app.parsing.parser import TradeParser


def test_parser_marks_potential_dca_for_review() -> None:
    parser = TradeParser()
    result = parser.parse("$AAPL can DCA 195 if it flushes")
    assert result.event_type is EventType.ADD
    assert result.dca_interpretation is DcaInterpretation.POTENTIAL
    assert result.review_required is True


def test_parser_scores_gold_signal() -> None:
    parser = TradeParser()
    result = parser.parse("$NVDA long 900 stop 880 tp1 930 tp2 950")
    assert result.event_type is EventType.ENTRY
    assert result.signal_completeness_tier is SignalCompletenessTier.GOLD
    assert result.review_required is False
