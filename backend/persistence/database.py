"""Explicit database configuration and transaction lifecycle helpers."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker


class DatabaseConfigurationError(ValueError):
    """The database configuration is missing or unusable."""


def _normalize_database_url(url: str) -> str:
    if not isinstance(url, str) or not url.strip():
        raise DatabaseConfigurationError("A database URL is required")
    url = url.strip()
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


def database_url_from_env() -> str:
    """Read DATABASE_URL without loading dotenv files or exposing its value."""
    url = os.environ.get("DATABASE_URL")
    if url is None or not url.strip():
        raise DatabaseConfigurationError("DATABASE_URL is required")
    return _normalize_database_url(url)


def create_database_engine(url: str | None = None) -> Engine:
    """Create an engine explicitly; no connection or schema is created here."""
    resolved_url = database_url_from_env() if url is None else _normalize_database_url(url)
    return create_engine(resolved_url, hide_parameters=True)


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create a session factory bound to the supplied engine."""
    return sessionmaker(bind=engine, class_=Session)


@contextmanager
def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    """Commit a successful unit of work, or roll it back on any failure."""
    session = factory()
    try:
        yield session
        session.commit()
    except BaseException:
        session.rollback()
        raise
    finally:
        session.close()


def validate_database_connection(engine: Engine) -> None:
    """Check connectivity without creating tables or modifying application data."""
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))