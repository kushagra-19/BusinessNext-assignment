"""SQLAlchemy engine + session factory.

Single source of truth for DB connectivity. Services obtain a session via
``session_scope()`` (context manager) or the ``SessionLocal`` factory.
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from config import config
from logging_config import get_logger
from models import Base

log = get_logger("db")

# ``check_same_thread`` False so Flask's threaded dev server can share the
# SQLite connection pool across request threads.
engine = create_engine(
    config.DB_URL,
    connect_args={"check_same_thread": False},
    future=True,
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)


def init_db() -> None:
    """Create all tables (idempotent)."""
    Base.metadata.create_all(engine)
    log.debug(f"Database is connected at: {config.DB_URL}")


@contextmanager
def session_scope() -> Iterator[Session]:
    """Transactional scope around a series of operations."""
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
