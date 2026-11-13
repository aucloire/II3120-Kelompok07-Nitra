from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.dependencies import get_db
from app.db import Base
from app.main import app
from app.models import Measurement, Pond, Prediction, Reading, Threshold
from app.schemas.monitoring import ParameterCode
from app.scripts.seed_demo import seed_demo
from app.services.predictions import record_prediction

OPERATOR_KEY = "prediction-operator-test-key-1234567"
ROOT = "/api/v1/ponds/P001/predictions/latest"


@pytest.fixture
def context(monkeypatch):
    monkeypatch.setenv("NITRA_OPERATOR_API_KEY", OPERATOR_KEY)
    monkeypatch.setenv("NITRA_PREDICTION_HORIZON_MINUTES", "60")
    monkeypatch.setenv("NITRA_PREDICTION_MAX_AGE_MINUTES", "60")
    monkeypatch.setenv("NITRA_PREDICTION_INPUT_MAX_AGE_MINUTES", "60")
    engine = create_engine(
        "sqlite+pysqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )

    @event.listens_for(engine, "connect")
    def foreign_keys(connection, record):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    with Session(engine) as db:
        seed_demo(db)
        db.add(Pond(id="P002", name="Kolam B"))
        db.commit()

    def override_get_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, engine
    app.dependency_overrides.clear()
    engine.dispose()


def headers():
    return {"X-Operator-Key": OPERATOR_KEY}


def source(db, *, pond_id="P001", code="DO", value="5.100", recorded_at=None):
    reading = Reading(
        pond_id=pond_id,
        source_type="simulation",
        source_identifier="TEST-SIM",
        recorded_at=recorded_at or datetime.now(timezone.utc) - timedelta(minutes=1),
        validation_status="valid",
    )
    db.add(reading)
    db.flush()
    db.add(
        Measurement(
            reading_id=reading.id,
            parameter_code=code,
            value=Decimal(value),
            validation_status="valid",
        )
    )
    db.flush()
    return reading.id


def publish(db, *, code=ParameterCode.DO, value="3.200", source_id=None, **fields):
    now = datetime.now(timezone.utc)
    if source_id is None:
        source_id = source(db, code=code.value)
    generated_at = fields.pop("generated_at", now)
    horizon = fields.pop("horizon_minutes", 60)
    return record_prediction(
        db,
        pond_id=fields.pop("pond_id", "P001"),
        parameter_code=code,
        predicted_value=Decimal(value),
        generated_at=generated_at,
        target_at=fields.pop("target_at", generated_at + timedelta(minutes=horizon)),
        horizon_minutes=horizon,
        model_version=fields.pop("model_version", "test-do-v1"),
        source_reading_id=source_id,
        **fields,
    )


def test_all_parameters_unavailable_before_ai_is_deployed(context):
    http, _ = context
    response = http.get(ROOT, headers=headers())
    assert response.status_code == 200
    data = response.json()
    assert data["pondId"] == "P001"
    assert [item["parameterCode"] for item in data["predictions"]] == [
        "DO", "PH", "TEMPERATURE", "SALINITY"
    ]
    assert all(item["predictionStatus"] == "unavailable" for item in data["predictions"])
    assert all(item["riskStatus"] == "unavailable" for item in data["predictions"])
    assert all(item["predictedValue"] is None for item in data["predictions"])
    assert all(item["modelVersion"] is None for item in data["predictions"])
    assert data["predictions"][1]["unit"] is None
    assert data["predictions"][3]["unit"] == "ppt"


def test_filter_and_access_control(context):
    http, _ = context
    assert http.get(ROOT).status_code == 401
    assert http.get(ROOT, headers={"X-Operator-Key": "wrong"}).status_code == 401
    response = http.get(ROOT + "?parameterCode=PH", headers=headers())
    assert response.status_code == 200
    assert len(response.json()["predictions"]) == 1
    assert response.json()["predictions"][0]["parameterCode"] == "PH"
    assert http.get(ROOT + "?parameterCode=BAD", headers=headers()).status_code == 422
    assert http.get("/api/v1/ponds/P999/predictions/latest", headers=headers()).status_code == 404


def test_internal_publisher_does_not_create_other_parameter_predictions(context):
    http, engine = context
    with Session(engine) as db:
        db.add(Threshold(pond_id="P001", parameter_code="DO", min_value=Decimal("4")))
        publish(db)
        db.commit()
    response = http.get(ROOT, headers=headers())
    assert response.status_code == 200
    rows = {item["parameterCode"]: item for item in response.json()["predictions"]}
    assert rows["DO"]["predictedValue"] == 3.2
    assert rows["DO"]["predictionStatus"] == "valid"
    assert rows["DO"]["riskStatus"] == "warning"
    assert rows["DO"]["modelVersion"] == "test-do-v1"
    assert rows["DO"]["horizonMinutes"] == 60
    assert rows["PH"]["predictionStatus"] == "unavailable"
    assert rows["TEMPERATURE"]["predictionStatus"] == "unavailable"
    assert rows["SALINITY"]["predictionStatus"] == "unavailable"


def test_no_threshold_does_not_produce_normal_risk(context):
    http, engine = context
    with Session(engine) as db:
        publish(db, code=ParameterCode.PH, value="7.800")
        db.commit()
    row = http.get(ROOT + "?parameterCode=PH", headers=headers()).json()["predictions"][0]
    assert row["predictionStatus"] == "valid"
    assert row["riskStatus"] == "unavailable"


def test_changed_threshold_invalidates_saved_risk_not_prediction(context):
    http, engine = context
    with Session(engine) as db:
        db.add(Threshold(pond_id="P001", parameter_code="DO", min_value=Decimal("4")))
        db.flush()
        publish(db, value="5.000")
        db.commit()
    before = http.get(ROOT + "?parameterCode=DO", headers=headers()).json()["predictions"][0]
    assert before["riskStatus"] == "normal"
    with Session(engine) as db:
        threshold = db.scalar(select(Threshold).where(Threshold.pond_id == "P001"))
        threshold.min_value = Decimal("6")
        db.commit()
    after = http.get(ROOT + "?parameterCode=DO", headers=headers()).json()["predictions"][0]
    assert after["predictedValue"] == 5.0
    assert after["predictionStatus"] == "valid"
    assert after["riskStatus"] == "unavailable"


def test_expired_forecast_does_not_reappear_as_valid(context):
    http, engine = context
    generated = datetime.now(timezone.utc) - timedelta(minutes=70)
    with Session(engine) as db:
        prior_reading = source(db, recorded_at=generated - timedelta(minutes=2))
        publish(db, source_id=prior_reading, generated_at=generated)
        db.commit()
    row = http.get(ROOT + "?parameterCode=DO", headers=headers()).json()["predictions"][0]
    assert row["predictedValue"] is None
    assert row["generatedAt"] is None
    assert row["targetAt"] is None
    assert row["predictionStatus"] == "unavailable"
    assert row["riskStatus"] == "unavailable"
    assert row["modelVersion"] == "test-do-v1"


def test_stale_source_is_rejected(context):
    _, engine = context
    with Session(engine) as db:
        stale = source(db, recorded_at=datetime.now(timezone.utc) - timedelta(hours=3))
        with pytest.raises(ValueError, match="stale"):
            publish(db, source_id=stale)
        assert db.scalar(select(Prediction)) is None


def test_invalid_measurement_and_cross_pond_source_rejected(context):
    _, engine = context
    with Session(engine) as db:
        valid = source(db)
        reading = db.get(Reading, valid)
        reading.pond_id = "P002"
        db.flush()
        with pytest.raises(ValueError, match="does not belong"):
            publish(db, source_id=valid)
        reading.pond_id = "P001"
        measured = db.scalar(select(Measurement).where(Measurement.reading_id == valid))
        measured.validation_status = "invalid"
        db.flush()
        with pytest.raises(ValueError, match="no valid measurement"):
            publish(db, source_id=valid)
        assert db.scalar(select(Prediction)) is None


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"horizon_minutes": 0}, "horizon_minutes"),
        ({"horizon_minutes": 60, "target_at": datetime.now(timezone.utc)}, "target_at"),
        ({"model_version": " "}, "model_version"),
        ({"generated_at": datetime.now(timezone.utc).replace(tzinfo=None)}, "generated_at"),
        ({"value": "-1.000"}, "predicted_value"),
        ({"value": "NaN"}, "predicted_value"),
    ],
)
def test_invalid_prediction_contract_rejected(context, overrides, message):
    _, engine = context
    with Session(engine) as db:
        with pytest.raises(ValueError, match=message):
            publish(db, **overrides)
        assert db.scalar(select(Prediction)) is None
