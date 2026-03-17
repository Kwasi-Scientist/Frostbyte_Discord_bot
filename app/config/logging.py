"""Logging setup for CLI commands and the live bot."""

from __future__ import annotations

import logging


def configure_logging(level: str) -> None:
    """Configure a plain, structured-enough application logger."""
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
