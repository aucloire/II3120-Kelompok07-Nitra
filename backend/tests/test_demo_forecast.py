"""Demonstration inference scope and prediction-read safety tests."""

import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.hybrid import DO_SOURCE_ID, POND_ID, POND_NAME
from app.db import Base
from app.models import Measurement, MeasurementEvidence, Pond, Prediction, Reading, Threshold
from app.schemas.monitoring import ParameterCode
from app.services.demo_forecast import history
from app.services.predictions import get_latest_predictions, record_prediction

VERSION = "demo-do-random-forest-v1-0123456789ab"


@pytest.fixture
def db(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("NITRA_ENABLE_DEMO_FORECASTS", "1")
    engine = create_engine("sqlite+pysqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([Pond(id=POND_ID, name=POND_NAME), Pond(id="P001", name="Other pond")])
        session.commit()
        yield session
    engine.dispose()


def add_reading(db, when, value=5.5, *, source=DO_SOURCE_ID, valid=True, evidence=True,
                pond=POND_ID):
    reading = Reading(pond_id=pond, recorded_at=when, source_type="simulation",
                      source_identifier=source, validation_status="valid" if valid else "invalid")
    db.add(reading)
    db.flush()
    measurement = Measurement(reading_id=reading.id, parameter_code="DO", unit="mg/L",
                              value=Decimal(str(value)), validation_status=reading.validation_status)
    db.add(measurement)
    db.flush()
    if evidence:
        db.add(MeasurementEvidence(
            measurement_id=measurement.id, record_kind="direct_input",
            input_decimal_text=str(value), submitted_timestamp_with_offset=when.isoformat(),
            declared_unit_token="mg/L", quality_status="simulated" if valid else "review_recommended",
            quality_signals=["simulated_source"],
        ))
    db.flush()
    return reading.id


def fill(db, now, *, count=12, spacing=300):
    return [add_reading(db, now - timedelta(seconds=(count - 1 - i) * spacing), 6 - i * .1)
            for i in range(count)]


def publish(db, now, reading_id, **kwargs):
    fields = dict(pond_id=POND_ID, parameter_code=ParameterCode.DO, predicted_value=Decimal("3.8"),
                  generated_at=now, target_at=now + timedelta(hours=1), horizon_minutes=60,
                  model_version=VERSION, source_reading_id=reading_id)
    fields.update(kwargs)
    return record_prediction(db, **fields)


def test_persist_and_read_demo_prediction(db):
    now = datetime.now(timezone.utc)
    ids = fill(db, now)
    db.add(Threshold(pond_id=POND_ID, parameter_code="DO", min_value=Decimal("4"), unit="mg/L"))
    db.flush()
    publish(db, now, ids[-1])
    db.commit()
    rows = {r["parameterCode"]: r for r in get_latest_predictions(db, POND_ID, None)["predictions"]}
    assert rows[ParameterCode.DO]["predictedValue"] == 3.8
    assert rows[ParameterCode.DO]["riskStatus"] == "warning"
    assert all(rows[c]["predictionStatus"] == "unavailable" for c in ParameterCode if c != ParameterCode.DO)


@pytest.mark.parametrize("kind", ["short", "fast", "stale", "mixed", "legacy", "invalid", "duplicate"])
def test_history_rejects_bad_input(db, kind):
    now = datetime.now(timezone.utc)
    if kind == "short":
        fill(db, now, count=11)
    elif kind == "fast":
        fill(db, now, spacing=5)
    elif kind == "stale":
        fill(db, now - timedelta(minutes=6))
    else:
        fill(db, now - timedelta(minutes=5))
        add_reading(db, now if kind != "duplicate" else now - timedelta(minutes=5),
                    source="OTHER" if kind == "mixed" else DO_SOURCE_ID,
                    valid=kind != "invalid", evidence=kind != "legacy")
    with pytest.raises(ValueError):
        history(db, now)


def test_new_reading_hides_previous_prediction(db):
    now = datetime.now(timezone.utc) - timedelta(seconds=10)
    ids = fill(db, now)
    publish(db, now, ids[-1])
    add_reading(db, now + timedelta(seconds=5), valid=False)
    row = get_latest_predictions(db, POND_ID, ParameterCode.DO)["predictions"][0]
    assert row["predictionStatus"] == "unavailable"
    assert row["predictedValue"] is None
    assert db.scalar(select(Prediction)) is not None


def test_disabled_or_nondevelopment_hides_prediction(db, monkeypatch):
    now = datetime.now(timezone.utc)
    publish(db, now, fill(db, now)[-1])
    for key, value in [("NITRA_ENABLE_DEMO_FORECASTS", "0"), ("APP_ENV", "production")]:
        monkeypatch.setenv(key, value)
        assert get_latest_predictions(db, POND_ID, ParameterCode.DO)["predictions"][0]["predictedValue"] is None
        monkeypatch.setenv("NITRA_ENABLE_DEMO_FORECASTS", "1")


def test_wrong_pond_and_version_rejected(db):
    now = datetime.now(timezone.utc)
    other = add_reading(db, now, pond="P001")
    with pytest.raises(ValueError, match="scope"):
        publish(db, now, other, pond_id="P001")
    last = fill(db, now)[-1]
    with pytest.raises(ValueError, match="scope"):
        publish(db, now, last, model_version="research-do")


def test_real_artifact_round_trip(db):
    model_dir = os.getenv("NITRA_DEMO_TEST_MODEL_DIR")
    if not model_dir:
        pytest.skip("Run with the self-trained local demonstration artifact in the AI container")
    from app.scripts.run_demo_forecast import run_once

    now = datetime.now(timezone.utc)
    fill(db, now)
    out = run_once(db, Path(model_dir), trusted=True)
    db.commit()
    assert out["status"] == "published" and out["writesPerformed"]
    assert out["deploymentEligible"] is False
    row = get_latest_predictions(db, POND_ID, ParameterCode.DO)["predictions"][0]
    assert row["predictedValue"] == out["predictedValue"]
    assert run_once(db, Path(model_dir), trusted=True)["status"] == "already_published"
    assert len(db.scalars(select(Prediction)).all()) == 1
