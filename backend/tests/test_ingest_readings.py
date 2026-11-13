"""HTTP and database tests for the first monitoring endpoint."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.dependencies import get_db
from app.db import Base
from app.main import app
from app.models import Measurement, Reading
from app.scripts.seed_demo import seed_demo

DEVICE_KEY = "test-ingest-key-only-not-for-production-12345"
OPERATOR_KEY = "test-operator-key-only-not-for-production-12345"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("NITRA_INGEST_API_KEY", DEVICE_KEY)
    monkeypatch.setenv("NITRA_OPERATOR_API_KEY", OPERATOR_KEY)
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(dbapi_connection, connection_record):
        dbapi_connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    with Session(engine) as db:
        seed_demo(db)
        seed_demo(db)  # Idempotency must not duplicate seed records.

    def override_get_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client, engine
    app.dependency_overrides.clear()
    engine.dispose()


def sample_payload():
    return {
        "sourceType": "simulation",
        "sourceIdentifier": "SIM-LOCAL",
        "recordedAt": datetime.now(timezone(timedelta(hours=7))).isoformat(),
        "measurements": [
            {"parameterCode": "PH", "value": 7.8, "unit": None},
            {"parameterCode": "TEMPERATURE", "value": 29.1, "unit": "°C"},
        ],
    }


def post(client, payload, headers=None, pond_id="P001"):
    return client.post(f"/api/v1/ponds/{pond_id}/readings", json=payload, headers=headers)


def test_seed_and_post_partial_reading_persists_measurements(client):
    http, engine = client
    response = post(http, sample_payload(), headers={"X-Device-Key": DEVICE_KEY})
    assert response.status_code == 201, response.text
    data = response.json()
    assert data["validationStatus"] == "valid"
    assert data["receivedAt"]

    with Session(engine) as db:
        reading = db.get(Reading, data["readingId"])
        assert reading is not None
        assert reading.source_type == "simulation"
        assert reading.source_identifier == "SIM-LOCAL"
        values = db.scalars(select(Measurement).where(Measurement.reading_id == reading.id)).all()
        assert {item.parameter_code for item in values} == {"PH", "TEMPERATURE"}
        assert all(item.validation_status == "valid" for item in values)


def test_missing_device_key_is_unauthorized(client):
    http, _ = client
    response = post(http, sample_payload())
    assert response.status_code == 401


def test_duplicate_parameter_rejected(client):
    http, _ = client
    payload = sample_payload()
    payload["measurements"].append(payload["measurements"][0])
    assert post(http, payload, {"X-Device-Key": DEVICE_KEY}).status_code == 422


def test_wrong_unit_rejected(client):
    http, _ = client
    payload = sample_payload()
    payload["measurements"][0]["unit"] = "mg/L"
    assert post(http, payload, {"X-Device-Key": DEVICE_KEY}).status_code == 422


def test_timezone_is_required(client):
    http, _ = client
    payload = sample_payload()
    payload["recordedAt"] = "2026-11-14T08:00:00"
    assert post(http, payload, {"X-Device-Key": DEVICE_KEY}).status_code == 422


def test_nonexistent_pond_rejected(client):
    http, _ = client
    response = post(http, sample_payload(), {"X-Device-Key": DEVICE_KEY}, "P999")
    assert response.status_code == 404


def test_iot_requires_known_registered_device(client):
    http, _ = client
    payload = sample_payload()
    payload.pop("sourceIdentifier")
    payload["sourceType"] = "iot"
    payload["deviceId"] = "SEN-UNKNOWN"
    assert post(http, payload, {"X-Device-Key": DEVICE_KEY}).status_code == 422

    payload["deviceId"] = "SEN-001"
    response = post(http, payload, {"X-Device-Key": DEVICE_KEY})
    assert response.status_code == 201, response.text


def test_manual_requires_different_key(client):
    http, _ = client
    payload = sample_payload()
    payload["sourceType"] = "manual"
    assert post(http, payload, {"X-Device-Key": DEVICE_KEY}).status_code == 401
    assert post(http, payload, {"X-Operator-Key": OPERATOR_KEY}).status_code == 201


def test_out_of_range_persists_as_invalid_without_being_classified_safe(client):
    http, engine = client
    payload = sample_payload()
    payload["measurements"][0]["value"] = 18.0  # Impossible pH on standard pH scale.
    response = post(http, payload, {"X-Device-Key": DEVICE_KEY})
    assert response.status_code == 201, response.text
    assert response.json()["validationStatus"] == "invalid"
    with Session(engine) as db:
        items = db.scalars(
            select(Measurement).where(Measurement.reading_id == response.json()["readingId"])
        ).all()
        assert {m.parameter_code: m.validation_status for m in items} == {
            "PH": "invalid", "TEMPERATURE": "valid"
        }


def test_misconfigured_key_fails_closed(client, monkeypatch):
    http, _ = client
    monkeypatch.delenv("NITRA_INGEST_API_KEY")
    response = post(http, sample_payload(), {"X-Device-Key": DEVICE_KEY})
    assert response.status_code == 503
