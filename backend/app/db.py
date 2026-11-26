from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.core.config import app_env, database_url


class Base(DeclarativeBase):
    pass


@lru_cache(maxsize=1)
def get_engine():
    """Create engine only when the database is first needed."""
    url = database_url()
    host = make_url(url).host or ""
    # Neon already pools server connections. Limit each warm serverless instance.
    if app_env() == "production" and host.endswith(".neon.tech") and host.split(".")[0].endswith("-pooler"):
        return create_engine(url, pool_pre_ping=True, pool_size=2, max_overflow=2, pool_timeout=20)
    return create_engine(url, pool_pre_ping=True)


def get_sessionmaker():
    return sessionmaker(bind=get_engine(), autoflush=False)
