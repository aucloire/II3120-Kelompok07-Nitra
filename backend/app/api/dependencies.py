"""Reusable request-scoped database session."""

from collections.abc import Iterator

from sqlalchemy.orm import Session

from app.db import get_sessionmaker


def get_db() -> Iterator[Session]:
    with get_sessionmaker()() as db:
        yield db
