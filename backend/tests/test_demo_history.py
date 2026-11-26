"""Synthetic history seeding and model publication for the local demo pond."""

import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.hybrid import DEMO_POND_ID, DEMO_POND_NAME, DEMO_SOURCE_ID, POND_ID
from app.db import Base
from app.models import (
    Aerator,
    Measurement,
    MeasurementEvidence,
    Pond,
    PondContext,
    Reading,
    Threshold,
)
from app.schemas.monitoring import ParameterCode, ReadingCreate
from app.scripts.seed_demo_history import seed_history
from app.services.demo_forecast import history
from app.services.monitoring import save_reading
from app.services.predictions import get_latest_predictions


@pytest.fixture
def db(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("NITRA_ENABLE_DEMO_FORECASTS", "1")
    engine = create_engine("sqlite+pysqlite://")
    Base.metadata.create_all(engine)
    with Session(engine, autoflush=False) as session:
        session.add_all([Pond(id=DEMO_POND_ID, name=DEMO_POND_NAME),
                         Pond(id=POND_ID, name="Hybrid")])
        session.flush()
        session.add(Aerator(id="AER-001", pond_id=DEMO_POND_ID, name="Unconnected demo"))
        session.commit()
        yield session
    engine.dispose()


def seed(db, scenario="declining"):
    result = seed_history(db, scenario=scenario, confirmed=True)
    db.commit()
    return result


def test_seed_three_parameters_and_provenance(db):
    result = seed(db)
    assert result["readingsAdded"] == 73
    assert result["measurementsAdded"] == 219
    readings = db.scalars(select(Reading)).all()
    assert all(r.pond_id == DEMO_POND_ID and r.source_type == "simulation"
               and r.source_identifier == DEMO_SOURCE_ID and r.device_id is None for r in readings)
    items = db.scalars(select(Measurement)).all()
    assert {m.parameter_code for m in items} == {"DO", "PH", "TEMPERATURE"}
    assert all(m.validation_status == "valid" for m in items)
    assert len(db.scalars(select(MeasurementEvidence)).all()) == 219
    inputs = history(db, datetime.now(timezone.utc), DEMO_POND_ID)
    assert inputs["readings"][-1]["value"] == 4.8
    assert db.get(PondContext, DEMO_POND_ID) is not None
    assert db.get(PondContext, POND_ID) is None


def test_repeat_does_not_duplicate_or_override_settings(db):
    seed(db)
    threshold = db.scalar(select(Threshold).where(Threshold.parameter_code == "DO"))
    threshold.min_value = Decimal("4.5")
    db.commit()
    assert seed(db)["status"] == "already_seeded"
    assert len(db.scalars(select(Reading)).all()) == 73
    assert threshold.min_value == Decimal("4.5")


def test_low_scenario_has_real_actual_warning(db):
    from app.models import Alert

    seed(db, "low")
    alert = db.scalar(select(Alert).where(Alert.parameter_code == "DO", Alert.status == "active"))
    assert alert is not None and alert.alert_type == "actual"


def test_requires_confirmation_and_development(db, monkeypatch):
    with pytest.raises(ValueError, match="confirmation"):
        seed_history(db, scenario="declining", confirmed=False)
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(ValueError, match="development"):
        seed(db)
    assert db.scalar(select(Reading)) is None


def test_connected_aerator_refused(db):
    db.get(Aerator, "AER-001").connection_status = "connected"
    db.commit()
    with pytest.raises(ValueError, match="unconnected"):
        seed(db)
    assert db.scalar(select(Reading)) is None


def test_recent_overlapping_history_refused(db):
    reading = Reading(pond_id=DEMO_POND_ID, source_type="simulation", source_identifier="OTHER",
                      recorded_at=datetime.now(timezone.utc) - timedelta(minutes=20),
                      validation_status="valid")
    db.add(reading)
    db.commit()
    with pytest.raises(ValueError, match="overlap"):
        seed(db)
    assert len(db.scalars(select(Reading)).all()) == 1


def test_reserved_source_cannot_enter_hybrid_pond(db):
    payload = ReadingCreate.model_validate({
        "sourceType": "simulation", "sourceIdentifier": DEMO_SOURCE_ID,
        "recordedAt": datetime.now(timezone.utc).isoformat(),
        "measurements": [{"parameterCode": "PH", "value": 7.7, "unit": None}],
    })
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as error:
        save_reading(db, POND_ID, payload)
    assert error.value.status_code == 422
    assert db.scalar(select(Reading)) is None


def test_seed_rolls_back_with_caller_transaction(db):
    seed_history(db, scenario="declining", confirmed=True)
    db.rollback()
    assert db.scalar(select(Reading)) is None
    assert db.scalar(select(Threshold)) is None
    assert db.get(PondContext, DEMO_POND_ID) is None


def test_trained_model_from_seeded_history(db):
    model_dir = os.getenv("NITRA_DEMO_TEST_MODEL_DIR")
    if not model_dir:
        pytest.skip("Requires self-trained local artifact")
    from app.scripts.run_demo_forecast import run_once

    seed(db)
    out = run_once(db, Path(model_dir), trusted=True, pond_id=DEMO_POND_ID)
    db.commit()
    assert out["status"] == "published"
    assert out["sourceIdentifier"] == DEMO_SOURCE_ID
    assert out["deploymentEligible"] is False
    rows = {row["parameterCode"]: row for row in get_latest_predictions(db, DEMO_POND_ID, None)["predictions"]}
    assert rows[ParameterCode.DO]["predictedValue"] == out["predictedValue"]
    assert all(rows[code]["predictionStatus"] == "unavailable" for code in ParameterCode if code != ParameterCode.DO)
    db.get(Aerator, "AER-001").connection_status = "connected"
    db.commit()
    assert get_latest_predictions(db, DEMO_POND_ID, ParameterCode.DO)["predictions"][0]["predictedValue"] is None
