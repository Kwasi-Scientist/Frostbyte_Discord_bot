from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.db.base import Base
from app.db.enums import Direction, EntryStyle, EventType, LinkConfidenceTier, SignalCompletenessTier, SignalStatus
from app.db.models import Channel, Guild, RawMessage, TradeSignal
from app.models.message_payloads import MessagePayload
from app.parsing.models import ParseResult
from app.services.linking import MessageLinker


def build_session() -> Session:
    engine = create_engine("sqlite+pysqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)()


def test_reply_link_gets_l1() -> None:
    session = build_session()
    guild = Guild(discord_guild_id=1, guild_name="Guild")
    channel = Channel(guild_id=1, analyst_id=None, discord_channel_id=10, channel_name="calls", parser_profile="generic")
    session.add(guild)
    session.flush()
    channel.guild_id = guild.id
    session.add(channel)
    session.flush()
    raw = RawMessage(
        channel_id=channel.id,
        analyst_id=None,
        discord_message_id=111,
        discord_author_id=1,
        author_name="Analyst",
        posted_at=datetime(2026, 3, 1, tzinfo=timezone.utc),
        message_url="https://discord.test/111",
        content="$AAPL long 190 stop 185 target 200",
        parser_version="v3",
        content_hash="x",
    )
    session.add(raw)
    session.flush()
    signal = TradeSignal(
        raw_message_id=raw.id,
        analyst_id=None,
        channel_id=channel.id,
        symbol="AAPL",
        direction=Direction.LONG,
        entry_style=EntryStyle.MARKET,
        entry_price_low=Decimal("190"),
        entry_price_high=Decimal("190"),
        stop_price=Decimal("185"),
        opened_at=datetime(2026, 3, 1, tzinfo=timezone.utc),
        status=SignalStatus.OPEN,
        signal_completeness_tier=SignalCompletenessTier.GOLD,
    )
    session.add(signal)
    session.commit()

    linker = MessageLinker(0.85)
    decision = linker.choose_link(
        session,
        channel_id=channel.id,
        analyst_id=None,
        payload=MessagePayload(
            discord_message_id=222,
            discord_channel_id=10,
            discord_guild_id=1,
            discord_author_id=1,
            author_name="Analyst",
            content="trimmed 50%",
            created_at=datetime(2026, 3, 1, 1, tzinfo=timezone.utc),
            edited_at=None,
            jump_url="https://discord.test/222",
            reply_to_message_id=111,
        ),
        parsed=ParseResult(event_type=EventType.TRIM, symbol="AAPL"),
    )
    assert decision.selected_trade_signal_id == signal.id
    assert decision.candidates[0].confidence_tier is LinkConfidenceTier.L1
