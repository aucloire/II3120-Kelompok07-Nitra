"""Exercise the synthetic scenario clock, source isolation and actual alerts."""

import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.hybrid import DEMO_POND_ID, DEMO_POND_NAME, DEMO_SOURCE_ID
from app.db import Base
from app.models import Aerator, Alert, Measurement, MeasurementEvidence, Pond, Reading
from app.scripts import seed_demo_history
from app.scripts.run_demo_scenario import advance, next_values
from app.services.monitoring import _utc


@pytest.fixture
def db(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("NITRA_ENABLE_DEMO_FORECASTS", "1")
    engine = create_engine("sqlite+pysqlite://")
    Base.metadata.create_all(engine)
    with Session(engine, autoflush=False) as session:
        session.add(Pond(id=DEMO_POND_ID, name=DEMO_POND_NAME))
        session.flush()
        session.add(Aerator(id="AER-001", pond_id=DEMO_POND_ID, name="Unconnected demo"))
        session.commit()
        yield session
    engine.dispose()


def seeded(db, monkeypatch, *, minutes=5, scenario="declining"):
    anchor = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(minutes=minutes)

    class SeedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return anchor if tz is not None else anchor.replace(tzinfo=None)

    with monkeypatch.context() as patch:
        patch.setattr(seed_demo_history, "datetime", SeedClock)
        seed_demo_history.seed_history(db, scenario=scenario, confirmed=True)
        db.commit()
    return anchor


def test_wait_without_future_or_duplicate_readings(db, monkeypatch):
    anchor = seeded(db, monkeypatch, minutes=1)
    out = advance(db, mode="decline")
    assert out["status"] == "waiting" and out["readingsAdded"] == 0
    assert datetime.fromisoformat(out["nextRecordedAt"]) == anchor + timedelta(minutes=5)
    assert len(db.scalars(select(Reading)).all()) == 73


def test_decline_on_grid_and_repeat(db, monkeypatch):
    anchor = seeded(db, monkeypatch)
    out = advance(db, mode="decline")
    db.commit()
    assert out["values"]["DO"] == 4.5 and out["readingsAdded"] == 1
    row = db.get(Reading, out["latestReadingId"])
    assert _utc(row.recorded_at) == anchor + timedelta(minutes=5)
    assert row.source_type == "simulation" and row.source_identifier == DEMO_SOURCE_ID
    assert row.device_id is None
    items = db.scalars(select(Measurement).where(Measurement.reading_id == row.id)).all()
    assert {item.parameter_code for item in items} == {"DO", "PH", "TEMPERATURE"}
    assert all(db.get(MeasurementEvidence, item.id).quality_status == "simulated" for item in items)
    assert advance(db, mode="decline")["readingsAdded"] == 0


def test_explicit_catch_up_holds_prior_intervals(db, monkeypatch):
    anchor = seeded(db, monkeypatch, minutes=15)
    with pytest.raises(ValueError, match="catch-up"):
        advance(db, mode="decline")
    out = advance(db, mode="decline", catch_up=True)
    db.commit()
    assert out["readingsAdded"] == 3
    rows = db.execute(select(Reading, Measurement).join(Measurement)
                      .where(Reading.recorded_at > anchor, Measurement.parameter_code == "DO")
                      .order_by(Reading.recorded_at)).all()
    assert [float(item.value) for _, item in rows] == [4.8, 4.8, 4.5]


def test_recovery_resolves_actual_warning(db, monkeypatch):
    seeded(db, monkeypatch, scenario="low")
    alert = db.scalar(select(Alert).where(Alert.parameter_code == "DO", Alert.status == "active"))
    assert alert is not None
    out = advance(db, mode="recover")
    db.commit()
    db.refresh(alert)
    assert out["values"]["DO"] == 4.2 and alert.status == "resolved"


def test_connected_aerator_refuses_writes(db, monkeypatch):
    seeded(db, monkeypatch)
    db.get(Aerator, "AER-001").connection_status = "connected"
    db.commit()
    with pytest.raises(ValueError, match="unconnected"):
        advance(db, mode="hold")
    assert len(db.scalars(select(Reading)).all()) == 73


def test_disabled_environment_refuses(db, monkeypatch):
    seeded(db, monkeypatch)
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(ValueError, match="Development"):
        advance(db, mode="hold")
    assert len(db.scalars(select(Reading)).all()) == 73


def test_catch_up_limit(db, monkeypatch):
    seeded(db, monkeypatch, minutes=365)
    with pytest.raises(ValueError, match="six hours"):
        advance(db, mode="hold", catch_up=True)
    assert len(db.scalars(select(Reading)).all()) == 73


def test_bounded_modes():
    values = {"DO": Decimal("2.9"), "PH": Decimal("7.5"), "TEMPERATURE": Decimal("28")}
    assert next_values(values, "decline")["DO"] == Decimal("2.8")
    assert next_values(values, "hold") == values
    assert next_values({**values, "DO": Decimal("6.1")}, "recover")["DO"] == Decimal("6.2")
    assert next_values(values, "recover")["PH"] == values["PH"]


def test_real_model_after_advance(db, monkeypatch):
    model_dir = os.getenv("NITRA_DEMO_TEST_MODEL_DIR")
    if not model_dir:
        pytest.skip("Requires self-trained local artifact")
    from app.schemas.monitoring import ParameterCode
    from app.scripts.run_demo_forecast import run_once
    from app.services.predictions import get_latest_predictions

    seeded(db, monkeypatch)
    out = advance(db, mode="decline")
    db.commit()
    forecast = run_once(db, Path(model_dir), trusted=True, pond_id=DEMO_POND_ID)
    db.commit()
    assert forecast["sourceReadingId"] == out["latestReadingId"]
    row = get_latest_predictions(db, DEMO_POND_ID, ParameterCode.DO)["predictions"][0]
    assert row["predictedValue"] == forecast["predictedValue"]
    assert forecast["deploymentEligible"] is False


def test_wrong_provenance_refused(db, monkeypatch):
    seeded(db, monkeypatch)
    latest = db.scalar(select(Reading).order_by(Reading.recorded_at.desc()).limit(1))
    item = db.scalar(select(Measurement).where(Measurement.reading_id == latest.id,
                                               Measurement.parameter_code == "PH"))
    db.get(MeasurementEvidence, item.id).quality_status = "observed_unverified"
    db.commit()
    with pytest.raises(ValueError, match="provenance"):
        advance(db, mode="hold")
    assert len(db.scalars(select(Reading)).all()) == 73


def test_caller_rollback_preserves_original_history(db, monkeypatch):
    seeded(db, monkeypatch)
    assert advance(db, mode="decline")["readingsAdded"] == 1
    db.rollback()
    assert len(db.scalars(select(Reading)).all()) == 73
    assert len(db.scalars(select(MeasurementEvidence)).all()) == 219
