from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.core.config import database_url


class Base(DeclarativeBase):
    pass


@lru_cache(maxsize=1)
def get_engine():
    """Create engine only when the database is first needed."""
    return create_engine(database_url(), pool_pre_ping=True)


def get_sessionmaker():
    return sessionmaker(bind=get_engine(), autoflush=False)
