from unittest.mock import patch

import pytest

from app.db import get_engine


@pytest.mark.parametrize(
    ("environment", "host", "expected"),
    [
        ("production", "ep-example-pooler.ap-southeast-1.aws.neon.tech", {
            "pool_size": 2, "max_overflow": 2, "pool_timeout": 20,
        }),
        ("development", "db", {}),
        ("production", "ep-example.ap-southeast-1.aws.neon.tech", {}),
        ("development", "ep-example-pooler.ap-southeast-1.aws.neon.tech", {}),
    ],
)
def test_engine_pool_configuration(monkeypatch, environment, host, expected):
    url = f"postgresql+psycopg://user:password@{host}/test"
    monkeypatch.setenv("APP_ENV", environment)
    monkeypatch.setenv("DATABASE_URL", url)
    get_engine.cache_clear()
    try:
        with patch("app.db.create_engine") as create:
            assert get_engine() is get_engine()
            create.assert_called_once_with(url, pool_pre_ping=True, **expected)
    finally:
        get_engine.cache_clear()
