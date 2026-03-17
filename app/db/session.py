"""Database engine and session helpers."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config.settings import AppSettings


@lru_cache(maxsize=4)
def build_engine(database_url: str) -> Engine:
    """Create a cached SQLAlchemy engine."""
    return create_engine(database_url, future=True, pool_pre_ping=True)


def build_session_factory(settings: AppSettings) -> sessionmaker[Session]:
    """Create a session factory for the current settings object."""
    return sessionmaker(bind=build_engine(settings.sync_database_url), expire_on_commit=False)


@contextmanager
def session_scope(settings: AppSettings) -> Iterator[Session]:
    """Commit-or-rollback session scope used by CLI commands and service calls."""
    factory = build_session_factory(settings)
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def ping_database(settings: AppSettings) -> None:
    """Raise if the database connection is unhealthy."""
    engine = build_engine(settings.sync_database_url)
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
