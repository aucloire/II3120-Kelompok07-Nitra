"""Offline tests for safety checks before the destructive temporary DB runner."""

import pytest
from sqlalchemy.engine import make_url

from app.scripts.run_iot_e2e import validate_base_database


@pytest.mark.parametrize(
    "url, enabled, expected",
    [
        ("postgresql+psycopg://nitra:pass@db:5432/nitra", "", "nitra"),
        ("postgresql+psycopg://nitra:pass@localhost:5432/nitra", "1", "nitra"),
        ("postgresql+psycopg://nitra:pass@db:5433/nitra", "1", "nitra"),
        ("postgresql+psycopg://nitra:pass@db:5432/nitra", "1", "other"),
        ("postgresql+psycopg://nitra:pass@db:5432/nitra_iot_e2e_123", "1", "nitra_iot_e2e_123"),
        ("sqlite:///nitra.db", "1", "nitra.db"),
        ("postgresql+psycopg://nitra:pass@db:5432/nitra", "1", ""),
    ],
)
def test_unapproved_database_is_refused(monkeypatch, url, enabled, expected):
    monkeypatch.setenv("APP_ENV", "development")
    with pytest.raises(ValueError):
        validate_base_database(make_url(url), enabled=enabled, expected_name=expected)


def test_non_development_mode_is_refused(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(ValueError, match="development"):
        validate_base_database(
            make_url("postgresql+psycopg://nitra:pass@db:5432/nitra"),
            enabled="1", expected_name="nitra",
        )


def test_explicit_local_development_database_is_allowed(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    assert validate_base_database(
        make_url("postgresql+psycopg://nitra:pass@db:5432/nitra"),
        enabled="1", expected_name="nitra",
    ) is None
