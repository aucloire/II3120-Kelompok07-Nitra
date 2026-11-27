"""Opt-in real PostgreSQL concurrency test. Never drop or truncate a database."""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier

import pytest
from sqlalchemy import create_engine, func, inspect, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from test_hosted_model import forest

from app.db import Base
from app.models import Measurement, MeasurementEvidence, Prediction, Reading
from app.scripts import initialize_hosted_demo
from app.services import simulation


def test_postgres_initialize_and_serialize_ticks(monkeypatch):
    url = os.getenv("NITRA_HOSTED_POSTGRES_TEST_URL")
    if not url:
        pytest.skip("Requires a new disposable PostgreSQL concurrency database")
    parsed = make_url(url)
    assert parsed.get_backend_name() == "postgresql" and parsed.database.startswith("nitra_demo_concurrency_")
    engine = create_engine(url)
    try:
        assert not inspect(engine).get_table_names(), "Use a new, empty test database"
        monkeypatch.setenv("APP_ENV", "development")
        monkeypatch.setenv("DATABASE_URL", url)
        monkeypatch.setenv("NITRA_ENABLE_HOSTED_DEMO", "1")
        monkeypatch.setenv("NITRA_ENABLE_DEMO_FORECASTS", "0")
        monkeypatch.setenv("NITRA_HOSTED_DEMO_DATABASE", parsed.database)
        monkeypatch.delenv("VERCEL_ENV", raising=False)
        monkeypatch.setattr(simulation, "load_forest", forest)
        Base.metadata.create_all(engine)
        anchor = datetime.now(timezone.utc).replace(microsecond=0)-timedelta(minutes=5)

        class SeedClock(datetime):
            @classmethod
            def now(cls, tz=None):
                return anchor if tz is not None else anchor.replace(tzinfo=None)

        monkeypatch.setattr(initialize_hosted_demo, "datetime", SeedClock)
        with Session(engine, autoflush=False) as db:
            result = initialize_hosted_demo.initialize(db)
            assert result["readingsAdded"] == 2016
            assert initialize_hosted_demo.initialize(db)["readingsAdded"] == 0
            db.rollback()
            assert db.scalar(select(func.count()).select_from(Measurement)) == 6048
            assert db.scalar(select(func.count()).select_from(MeasurementEvidence)) == 6048
        barrier = Barrier(4)

        def run():
            with Session(engine, autoflush=False) as db:
                barrier.wait(timeout=30)
                result = simulation.advance(db)
                db.commit()
                return result

        with ThreadPoolExecutor(max_workers=4) as executor:
            results = list(executor.map(lambda _: run(), range(4)))
        assert sum(r["readingsAdded"] for r in results) == 1
        assert sum(r["predictionsAdded"] for r in results) == 3
        with Session(engine) as db:
            assert db.scalar(select(func.count()).select_from(Reading)) == 2017
            assert db.scalar(select(func.count()).select_from(Prediction)) == 3
    finally:
        engine.dispose()
