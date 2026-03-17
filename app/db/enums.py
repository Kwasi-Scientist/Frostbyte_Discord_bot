"""String enums used by both the ORM and the domain services."""

from __future__ import annotations

from enum import StrEnum


class AssetClass(StrEnum):
    EQUITY = "equity"
    OPTION = "option"
    CRYPTO = "crypto"
    FUTURE = "future"
    FX = "fx"
    OTHER = "other"


class Direction(StrEnum):
    LONG = "long"
    SHORT = "short"


class MessageParseStatus(StrEnum):
    PENDING = "pending"
    PARSED = "parsed"
    NEEDS_REVIEW = "needs_review"
    IGNORED = "ignored"
    ERROR = "error"


class EntryStyle(StrEnum):
    MARKET = "market"
    LIMIT = "limit"
    ZONE = "zone"
    BREAKOUT = "breakout"
    BREAKDOWN = "breakdown"
    STARTER = "starter"
    OTHER = "other"


class SignalStatus(StrEnum):
    OPEN = "open"
    CLOSED = "closed"
    CANCELLED = "cancelled"


class EventType(StrEnum):
    ENTRY = "ENTRY"
    ADD = "ADD"
    TRIM = "TRIM"
    EXIT = "EXIT"
    STOP_MOVE = "STOP_MOVE"
    STOP_HIT = "STOP_HIT"
    TARGET_HIT = "TARGET_HIT"
    BREAKEVEN_EXIT = "BREAKEVEN_EXIT"
    CANCEL = "CANCEL"
    COMMENTARY = "COMMENTARY"


class FillCertainty(StrEnum):
    CONFIRMED = "confirmed"
    POSSIBLE = "possible"
    INFERRED = "inferred"


class SizeBasis(StrEnum):
    EXPLICIT_FRACTION = "explicit_fraction"
    EQUAL_LOT_ASSUMED = "equal_lot_assumed"
    UNKNOWN = "unknown"


class ResolutionStatus(StrEnum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"
    AMBIGUOUS = "AMBIGUOUS"
    CANCELLED = "CANCELLED"


class Outcome(StrEnum):
    WIN = "WIN"
    LOSS = "LOSS"
    BREAKEVEN = "BREAKEVEN"
    OPEN = "OPEN"
    AMBIGUOUS = "AMBIGUOUS"
    CANCELLED = "CANCELLED"


class ReviewStatus(StrEnum):
    QUEUED = "queued"
    APPROVED = "approved"
    REJECTED = "rejected"
    FIXED = "fixed"


class ReportMode(StrEnum):
    OFFICIAL = "official"
    RESEARCH = "research"


class LinkConfidenceTier(StrEnum):
    L1 = "L1"
    L2 = "L2"
    L3 = "L3"
    L4 = "L4"


class SignalCompletenessTier(StrEnum):
    GOLD = "Gold"
    SILVER = "Silver"
    BRONZE = "Bronze"
    DUST = "Dust"


class OutcomeCertaintyTier(StrEnum):
    O1 = "O1"
    O2 = "O2"
    O3 = "O3"
    O4 = "O4"


class DcaInterpretation(StrEnum):
    NOT_APPLICABLE = "not_applicable"
    POTENTIAL = "potential"
    CONFIRMED_UNKNOWN_SIZE = "confirmed_unknown_size"
    CONFIRMED_KNOWN_SIZE = "confirmed_known_size"
    RESEARCH_ASSUMED = "research_assumed"


class RevisionKind(StrEnum):
    CREATE = "create"
    EDIT = "edit"
    DELETE = "delete"


class MetricScope(StrEnum):
    ANALYST = "analyst"
    SERVER = "server"
