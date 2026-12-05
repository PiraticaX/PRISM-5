"""Database engine and session management (PostgreSQL via SQLAlchemy 2)."""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings


class Base(DeclarativeBase):
    pass


# Every session runs in UTC whatever the server default (e.g. Homebrew PostgreSQL uses the local zone).
_UTC = {"options": "-c timezone=UTC"}
engine = create_engine(settings.database_url, pool_pre_ping=True, pool_size=10, max_overflow=20, future=True, connect_args=_UTC)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)


def rebind(url: str) -> None:
    """Rebind the global engine (used by tests and CLI tools)."""
    global engine
    engine.dispose()
    engine = create_engine(url, pool_pre_ping=True, future=True, connect_args=_UTC)
    SessionLocal.configure(bind=engine)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
