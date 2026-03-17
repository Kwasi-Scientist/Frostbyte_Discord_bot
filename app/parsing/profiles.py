"""Analyst parser profiles."""

from __future__ import annotations

from dataclasses import dataclass, field
import re


@dataclass(frozen=True, slots=True)
class ParserProfile:
    """Analyst-specific parser hints layered on top of the generic parser."""

    name: str
    long_aliases: tuple[str, ...] = ("long", "calls", "bought", "buying", "starter")
    short_aliases: tuple[str, ...] = ("short", "puts", "shorting")
    extra_entry_hints: tuple[str, ...] = ()
    extra_add_hints: tuple[str, ...] = ()
    extra_stop_hints: tuple[str, ...] = ()
    extra_commentary_hints: tuple[str, ...] = ()
    symbol_blacklist: tuple[str, ...] = field(
        default_factory=lambda: ("TP", "SL", "BE", "USD", "USDT", "CALLS", "PUTS", "DCA")
    )

    def alias_pattern(self, values: tuple[str, ...]) -> re.Pattern[str]:
        """Build a regex from the profile's configured aliases."""
        escaped = [re.escape(value) for value in values if value]
        return re.compile(r"\b(" + "|".join(escaped) + r")\b", re.IGNORECASE) if escaped else re.compile("$^")


GENERIC_PROFILE = ParserProfile(name="generic")
ICEBERG_PROFILE = ParserProfile(
    name="iceberg",
    extra_entry_hints=("starter here", "pilot here"),
    extra_add_hints=("reloaded", "re-hit starter"),
    extra_stop_hints=("invalid under", "risk off under"),
)

PROFILE_REGISTRY = {profile.name: profile for profile in (GENERIC_PROFILE, ICEBERG_PROFILE)}
