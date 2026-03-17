"""Conservative, rule-based parser for Discord trade messages."""

from __future__ import annotations

from decimal import Decimal
import re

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
from app.parsing.models import ParseResult, ParsedTarget
from app.parsing.profiles import GENERIC_PROFILE, PROFILE_REGISTRY, ParserProfile


def decimal_or_none(value: str | None) -> Decimal | None:
    """Convert a numeric string to Decimal without silently defaulting."""
    return Decimal(value) if value is not None else None


class TradeParser:
    """
    Conservative parser with analyst-specific profile hooks.

    The parser never invents missing fields. When a message looks actionable but
    stays ambiguous, it raises the review flag and records plain-English reasons.
    """

    symbol_patterns = (
        re.compile(r"\$([A-Z]{1,10})\b"),
        re.compile(r"\b([A-Z]{2,10})\b"),
        re.compile(r"\b([A-Z]{2,12}(?:USD|USDT))\b", re.IGNORECASE),
    )
    price = r"(?P<price>\d+(?:\.\d+)?)"
    price_range = r"(?P<p1>\d+(?:\.\d+)?)\s*[-/]\s*(?P<p2>\d+(?:\.\d+)?)"

    entry_patterns = (
        re.compile(rf"\b(entry|entered|in|starter|bought|buying|long)\b.*?{price_range}", re.IGNORECASE),
        re.compile(rf"\b(entry|entered|in|starter|bought|buying|long)\b.*?@?\s*{price}", re.IGNORECASE),
        re.compile(rf"\b(short|shorting)\b.*?{price_range}", re.IGNORECASE),
        re.compile(rf"\b(short|shorting)\b.*?@?\s*{price}", re.IGNORECASE),
        re.compile(r"\bstarter here\b", re.IGNORECASE),
        re.compile(r"\bmarket here\b", re.IGNORECASE),
    )
    stop_patterns = (
        re.compile(rf"\b(stop|sl)\b.*?@?\s*{price}", re.IGNORECASE),
        re.compile(rf"\b(cut|out|invalidate|invalid below|invalid above|below|above)\b.*?@?\s*{price}", re.IGNORECASE),
    )
    qty_patterns = (
        re.compile(r"\btrim(?:med)?\s+(\d+)%", re.IGNORECASE),
        re.compile(r"\bsold\s+(\d+)%", re.IGNORECASE),
        re.compile(r"\b(took|take)\s+(\d+)%", re.IGNORECASE),
        re.compile(r"\b(half|1/2)\b", re.IGNORECASE),
        re.compile(r"\b(third|1/3)\b", re.IGNORECASE),
        re.compile(r"\b(quarter|1/4)\b", re.IGNORECASE),
    )

    possible_fill_hints = re.compile(
        r"\b(can dca|could dca|would dca|may dca|dca zone|dca area|would add|can add)\b",
        re.IGNORECASE,
    )
    confirmed_fill_hints = re.compile(
        r"\b(added|adding here|dcaed|averaged in|reloaded here|took more)\b",
        re.IGNORECASE,
    )

    event_keywords = {
        EventType.BREAKEVEN_EXIT: re.compile(
            r"\b(stopped at be|stopped at break even|out at be|flat on rest|flat rest)\b",
            re.IGNORECASE,
        ),
        EventType.STOP_MOVE: re.compile(
            r"\b(move(?:d)? stop to be|move(?:d)? stop to break even|stop to be|stop to breakeven)\b",
            re.IGNORECASE,
        ),
        EventType.STOP_HIT: re.compile(r"\b(stopped|stopped out|hit stop|sl hit|cut it)\b", re.IGNORECASE),
        EventType.TRIM: re.compile(
            r"\b(trim|trimmed|took some|took partial|partials|sold some|scaled out)\b",
            re.IGNORECASE,
        ),
        EventType.EXIT: re.compile(r"\b(all out|closed|fully out|exited|out here)\b", re.IGNORECASE),
        EventType.ADD: re.compile(r"\b(add|added|adding|dca(?:ed)?|reloaded|averaged)\b", re.IGNORECASE),
        EventType.CANCEL: re.compile(r"\b(cancel|cancelled|no trade|never triggered)\b", re.IGNORECASE),
        EventType.ENTRY: re.compile(
            r"\b(bought|buying|entered|entry|starter|market here|long here|short here)\b",
            re.IGNORECASE,
        ),
    }

    def parse(self, raw_text: str, *, profile_name: str = "generic") -> ParseResult:
        """Parse one Discord message into a conservative structured result."""
        profile = PROFILE_REGISTRY.get(profile_name, GENERIC_PROFILE)
        text = self.normalize(raw_text)
        event_type = self.detect_event_type(text, profile)
        symbol = self.extract_symbol(text, profile)
        direction = self.extract_direction(text, profile)
        asset_class = self.detect_asset_class(text)
        entry_style, entry_low, entry_high = self.extract_entry(text)
        stop_price, invalidation_text = self.extract_stop(text)
        targets = self.extract_targets(text)
        qty_fraction, size_basis = self.extract_qty_fraction(text)
        fill_certainty = self.detect_fill_certainty(text, event_type)
        dca_interpretation = self.classify_dca_interpretation(event_type, fill_certainty, qty_fraction)
        signal_tier, signal_score = self.score_signal_completeness(
            symbol=symbol,
            direction=direction,
            entry_low=entry_low,
            stop_price=stop_price,
            targets=targets,
        )
        parser_confidence = self.score_parse(
            event_type=event_type,
            symbol=symbol,
            direction=direction,
            entry_low=entry_low,
            entry_high=entry_high,
            stop_price=stop_price,
            targets=targets,
            fill_certainty=fill_certainty,
        )

        reasons: list[str] = []
        review_required = False

        if event_type is not EventType.COMMENTARY and symbol is None:
            review_required = True
            reasons.append("No symbol extracted from actionable message.")
        if event_type is EventType.ENTRY and direction is None:
            review_required = True
            reasons.append("No direction extracted from entry message.")
        if event_type is EventType.ADD and dca_interpretation is DcaInterpretation.POTENTIAL:
            review_required = True
            reasons.append("Potential DCA zone stored, but not applied to official cost basis.")
        if event_type in {EventType.TRIM, EventType.EXIT, EventType.TARGET_HIT} and qty_fraction is None:
            reasons.append("Exit size not explicit. Official mode will stay conservative.")
        if parser_confidence < 0.60 and event_type is not EventType.COMMENTARY:
            review_required = True
            reasons.append("Low parser confidence.")

        return ParseResult(
            event_type=event_type,
            symbol=symbol,
            asset_class=asset_class,
            direction=direction,
            entry_style=entry_style,
            entry_low=entry_low,
            entry_high=entry_high,
            stop_price=stop_price,
            invalidation_text=invalidation_text,
            targets=targets,
            qty_fraction=qty_fraction,
            fill_certainty=fill_certainty,
            size_basis=size_basis,
            dca_interpretation=dca_interpretation,
            parser_confidence=parser_confidence,
            signal_completeness_tier=signal_tier,
            signal_completeness_score=signal_score,
            review_required=review_required,
            reasons=reasons,
            profile_used=profile.name,
        )

    def normalize(self, text: str) -> str:
        """Collapse whitespace before running the pattern set."""
        return re.sub(r"\s+", " ", text.replace("\n", " ")).strip()

    def detect_asset_class(self, text: str) -> AssetClass:
        """Infer whether the message is about equities, options, or crypto."""
        if re.search(r"\b(call|calls|put|puts|weeklies|0dte)\b", text, re.IGNORECASE):
            return AssetClass.OPTION
        if re.search(r"\b(BTC|ETH|SOL|USDT|USD)\b", text, re.IGNORECASE):
            return AssetClass.CRYPTO
        return AssetClass.EQUITY

    def extract_symbol(self, text: str, profile: ParserProfile) -> str | None:
        """Extract a symbol while avoiding common trade shorthand tokens."""
        explicit = self.symbol_patterns[0].search(text)
        if explicit:
            return explicit.group(1).upper()

        crypto = self.symbol_patterns[2].search(text)
        if crypto:
            return crypto.group(1).upper()

        blacklist = set(profile.symbol_blacklist)
        for candidate in self.symbol_patterns[1].findall(text):
            candidate = candidate.upper()
            if candidate not in blacklist and 2 <= len(candidate) <= 10:
                return candidate
        return None

    def extract_direction(self, text: str, profile: ParserProfile) -> Direction | None:
        """Infer direction with profile-specific aliases."""
        long_hit = bool(profile.alias_pattern(profile.long_aliases).search(text))
        short_hit = bool(profile.alias_pattern(profile.short_aliases).search(text))
        if long_hit and not short_hit:
            return Direction.LONG
        if short_hit and not long_hit:
            return Direction.SHORT
        return None

    def detect_event_type(self, text: str, profile: ParserProfile) -> EventType:
        """Pick the first matching lifecycle event in conservative priority order."""
        if any(hint.lower() in text.lower() for hint in profile.extra_commentary_hints):
            return EventType.COMMENTARY
        for event_type in (
            EventType.BREAKEVEN_EXIT,
            EventType.STOP_MOVE,
            EventType.STOP_HIT,
            EventType.TRIM,
            EventType.EXIT,
            EventType.ADD,
            EventType.CANCEL,
            EventType.ENTRY,
        ):
            if self.event_keywords[event_type].search(text):
                return event_type
        direction = self.extract_direction(text, profile)
        entry_style, entry_low, entry_high = self.extract_entry(text)
        stop_price, _ = self.extract_stop(text)
        targets = self.extract_targets(text)
        if direction and (entry_low or entry_high or stop_price or targets):
            return EventType.ENTRY
        return EventType.COMMENTARY

    def extract_entry(self, text: str) -> tuple[EntryStyle, Decimal | None, Decimal | None]:
        """Extract a direct entry price or an entry zone."""
        for pattern in self.entry_patterns:
            match = pattern.search(text)
            if not match:
                continue
            groups = match.groupdict()
            if groups.get("p1") and groups.get("p2"):
                low = decimal_or_none(groups["p1"])
                high = decimal_or_none(groups["p2"])
                assert low is not None and high is not None
                ordered = sorted((low, high))
                return EntryStyle.ZONE, ordered[0], ordered[1]
            if groups.get("price"):
                price = decimal_or_none(groups["price"])
                return EntryStyle.MARKET, price, price
        if re.search(r"\bstarter here\b", text, re.IGNORECASE):
            return EntryStyle.STARTER, None, None
        return EntryStyle.MARKET, None, None

    def extract_stop(self, text: str) -> tuple[Decimal | None, str | None]:
        """Extract a stop or invalidation reference."""
        for pattern in self.stop_patterns:
            match = pattern.search(text)
            if match and match.groupdict().get("price"):
                return decimal_or_none(match.group("price")), match.group(0)
        return None, None

    def extract_targets(self, text: str) -> list[ParsedTarget]:
        """Extract numbered targets or short target lists."""
        targets: list[ParsedTarget] = []
        numbered = {
            1: re.compile(r"\b(tp1|t1|target 1)\b.*?@?\s*(?P<price>\d+(?:\.\d+)?)", re.IGNORECASE),
            2: re.compile(r"\b(tp2|t2|target 2)\b.*?@?\s*(?P<price>\d+(?:\.\d+)?)", re.IGNORECASE),
            3: re.compile(r"\b(tp3|t3|target 3)\b.*?@?\s*(?P<price>\d+(?:\.\d+)?)", re.IGNORECASE),
        }
        for order, pattern in numbered.items():
            match = pattern.search(text)
            if match:
                targets.append(ParsedTarget(order, Decimal(match.group("price"))))

        if targets:
            return sorted(targets, key=lambda target: target.target_order)

        simple = re.search(
            r"\btargets?\b.*?(?P<p1>\d+(?:\.\d+)?)\s*[/,-]\s*(?P<p2>\d+(?:\.\d+)?)",
            text,
            re.IGNORECASE,
        )
        if simple:
            return [
                ParsedTarget(1, Decimal(simple.group("p1"))),
                ParsedTarget(2, Decimal(simple.group("p2"))),
            ]
        return []

    def extract_qty_fraction(self, text: str) -> tuple[Decimal | None, SizeBasis | None]:
        """Extract an explicit trim or add size when the analyst gives one."""
        for pattern in self.qty_patterns:
            match = pattern.search(text)
            if not match:
                continue
            token = next((group for group in match.groups() if group), None)
            if token is None:
                continue
            token = token.lower()
            if token in {"half", "1/2"}:
                return Decimal("0.5"), SizeBasis.EXPLICIT_FRACTION
            if token in {"third", "1/3"}:
                return Decimal("0.333333"), SizeBasis.EXPLICIT_FRACTION
            if token in {"quarter", "1/4"}:
                return Decimal("0.25"), SizeBasis.EXPLICIT_FRACTION
            return Decimal(token) / Decimal("100"), SizeBasis.EXPLICIT_FRACTION
        return None, None

    def detect_fill_certainty(self, text: str, event_type: EventType) -> FillCertainty:
        """Decide whether an add/DCA reference is executed or only hypothetical."""
        if event_type is not EventType.ADD:
            return FillCertainty.CONFIRMED
        if self.possible_fill_hints.search(text):
            return FillCertainty.POSSIBLE
        if self.confirmed_fill_hints.search(text):
            return FillCertainty.CONFIRMED
        return FillCertainty.INFERRED

    def classify_dca_interpretation(
        self,
        event_type: EventType,
        fill_certainty: FillCertainty,
        qty_fraction: Decimal | None,
    ) -> DcaInterpretation:
        """Store a clear official-vs-research DCA interpretation marker."""
        if event_type is not EventType.ADD:
            return DcaInterpretation.NOT_APPLICABLE
        if fill_certainty is FillCertainty.POSSIBLE:
            return DcaInterpretation.POTENTIAL
        if qty_fraction is None:
            return DcaInterpretation.CONFIRMED_UNKNOWN_SIZE
        return DcaInterpretation.CONFIRMED_KNOWN_SIZE

    def score_signal_completeness(
        self,
        *,
        symbol: str | None,
        direction: Direction | None,
        entry_low: Decimal | None,
        stop_price: Decimal | None,
        targets: list[ParsedTarget],
    ) -> tuple[SignalCompletenessTier, float]:
        """Assign the Gold/Silver/Bronze/Dust tier used in docs and tests."""
        if symbol and direction and entry_low and stop_price and targets:
            return SignalCompletenessTier.GOLD, 1.0
        if symbol and direction and entry_low and (stop_price or targets):
            return SignalCompletenessTier.SILVER, 0.80
        if symbol and direction:
            return SignalCompletenessTier.BRONZE, 0.45
        if symbol and entry_low:
            return SignalCompletenessTier.BRONZE, 0.45
        return SignalCompletenessTier.DUST, 0.10

    def score_parse(
        self,
        *,
        event_type: EventType,
        symbol: str | None,
        direction: Direction | None,
        entry_low: Decimal | None,
        entry_high: Decimal | None,
        stop_price: Decimal | None,
        targets: list[ParsedTarget],
        fill_certainty: FillCertainty,
    ) -> float:
        """Generate a conservative parser confidence between 0 and 1."""
        score = 0.0
        if event_type is not EventType.COMMENTARY:
            score += 0.20
        if symbol:
            score += 0.25
        if direction:
            score += 0.15
        if entry_low or entry_high or event_type in {
            EventType.STOP_MOVE,
            EventType.STOP_HIT,
            EventType.TRIM,
            EventType.EXIT,
            EventType.BREAKEVEN_EXIT,
            EventType.ADD,
        }:
            score += 0.15
        if stop_price:
            score += 0.10
        if targets:
            score += 0.10
        if event_type in {
            EventType.ENTRY,
            EventType.TRIM,
            EventType.EXIT,
            EventType.STOP_HIT,
            EventType.STOP_MOVE,
            EventType.BREAKEVEN_EXIT,
            EventType.ADD,
        }:
            score += 0.05
        if fill_certainty is FillCertainty.POSSIBLE:
            score -= 0.10
        if fill_certainty is FillCertainty.INFERRED:
            score -= 0.05
        return max(0.0, min(score, 1.0))
