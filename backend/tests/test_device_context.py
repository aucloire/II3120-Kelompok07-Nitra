from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.dependencies import get_db
from app.db import Base
from app.main import app
from app.models import Device, Pond, PondContext, Reading
from app.scripts.seed_demo import seed_demo

INGEST_KEY = "m2f-ingest-test-credential-123456789"
OPERATOR_KEY = "m2f-operator-test-credential-123456789"
MANAGER_KEY = "m2f-manager-test-credential-123456789"
ROOT = "/api/v1/ponds/P001"


@pytest.fixture
def context(monkeypatch):
    monkeypatch.setenv("NITRA_INGEST_API_KEY", INGEST_KEY)
    monkeypatch.setenv("NITRA_OPERATOR_API_KEY", OPERATOR_KEY)
    monkeypatch.setenv("NITRA_MANAGER_API_KEY", MANAGER_KEY)
    monkeypatch.setenv("NITRA_DEVICE_MAX_AGE_MINUTES", "60")
    engine = create_engine(
        "sqlite+pysqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(dbapi_connection, connection_record):
        dbapi_connection.execute("PRAGMA foreign_keys=ON")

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


def operator():
    return {"X-Operator-Key": OPERATOR_KEY}


def manager():
    return {"X-Manager-Key": MANAGER_KEY}


def ingest(http, source_type="iot", value=7.8):
    body = {
        "sourceType": source_type,
        "recordedAt": datetime.now(timezone.utc).isoformat(),
        "measurements": [{"parameterCode": "PH", "value": value, "unit": None}],
    }
    if source_type == "iot":
        body["deviceId"] = "SEN-001"
    else:
        body["sourceIdentifier"] = "SIM-M2F"
    response = http.post(
        ROOT + "/readings", headers={"X-Device-Key": INGEST_KEY}, json=body
    )
    assert response.status_code == 201, response.text
    return response.json()["readingId"]


def device_status(http):
    result = http.get(ROOT + "/devices/status", headers=operator())
    assert result.status_code == 200, result.text
    return result.json()["devices"][0]


def culture_context(http):
    result = http.get(ROOT + "/context", headers=operator())
    assert result.status_code == 200, result.text
    return result.json()


def test_devices_without_iot_reading_do_not_claim_online(context):
    http, _ = context
    item = device_status(http)
    assert item["deviceId"] == "SEN-001"
    assert item["connectionStatus"] == "unknown"
    assert item["dataFreshnessStatus"] == "missing"
    assert item["lastSeenAt"] is None
    assert item["lastReadingValidationStatus"] == "unavailable"
    assert item["statusBasis"] == "no_iot_readings"


def test_simulation_does_not_count_as_registered_iot_activity(context):
    http, _ = context
    ingest(http, source_type="simulation")
    assert device_status(http)["lastSeenAt"] is None


def test_recent_iot_reading_reports_fresh_data_not_verified_connection(context):
    http, _ = context
    ingest(http, source_type="iot")
    item = device_status(http)
    assert item["dataFreshnessStatus"] == "fresh"
    assert item["lastSeenAt"] is not None
    assert item["connectionStatus"] == "unknown"
    assert item["statusBasis"] == "iot_reading_activity"
    assert item["lastReadingValidationStatus"] == "valid"


def test_invalid_iot_reading_is_not_marked_valid(context):
    http, _ = context
    ingest(http, source_type="iot", value=20.0)
    item = device_status(http)
    assert item["lastReadingValidationStatus"] == "invalid"
    assert item["dataFreshnessStatus"] == "fresh"


def test_stale_device_and_disabled_device_are_distinguished(context):
    http, engine = context
    reading_id = ingest(http)
    with Session(engine) as db:
        reading = db.get(Reading, reading_id)
        reading.recorded_at = datetime.now(timezone.utc) - timedelta(hours=2)
        db.commit()
    item = device_status(http)
    assert item["dataFreshnessStatus"] == "stale"
    assert datetime.fromisoformat(item["lastSeenAt"]) > datetime.fromisoformat(item["lastRecordedAt"])
    with Session(engine) as db:
        db.get(Device, "SEN-001").is_active = False
        db.commit()
    item = device_status(http)
    assert item["connectionStatus"] == "disabled"
    assert item["isActive"] is False


def test_device_status_requires_operator_key_and_known_pond(context):
    http, _ = context
    assert http.get(ROOT + "/devices/status").status_code == 401
    assert http.get(ROOT + "/devices/status", headers=manager()).status_code == 401
    assert http.get("/api/v1/ponds/P999/devices/status", headers=operator()).status_code == 404
    assert http.get("/api/v1/ponds/P002/devices/status", headers=operator()).json() == {
        "pondId": "P002", "devices": []
    }


def test_default_context_is_unknown_not_fake_status(context):
    http, _ = context
    result = culture_context(http)
    assert result["pondId"] == "P001"
    assert result["commodity"] == "udang_vaname"
    assert result["cultureStage"] is None
    assert result["estimatedBiomassKg"] is None
    assert result["aeratorStatus"] == "unknown"
    assert result["aeratorStatusSource"] == "unavailable"
    assert result["updatedAt"] is None


def test_context_patch_requires_manager_authorization(context):
    http, _ = context
    body = {"cultureStage": "pembesaran"}
    assert http.patch(ROOT + "/context", json=body).status_code == 401
    assert http.patch(ROOT + "/context", headers=operator(), json=body).status_code == 401
    assert http.get(ROOT + "/context").status_code == 401
    assert http.patch(ROOT + "/context", headers=manager(), json=body).status_code == 200


def test_context_patch_is_partial_and_aerator_status_is_manual_only(context):
    http, engine = context
    feeding_at = (datetime.now(timezone.utc) - timedelta(hours=2)).replace(microsecond=0)
    feed_local = feeding_at.astimezone(timezone(timedelta(hours=7)))
    body = {
        "cultureStage": "pembesaran",
        "estimatedBiomassKg": 120.25,
        "aeratorStatus": "off",
        "lastFeedingAt": feed_local.isoformat(),
    }
    result = http.patch(ROOT + "/context", headers=manager(), json=body)
    assert result.status_code == 200, result.text
    changed = result.json()
    assert changed["cultureStage"] == "pembesaran"
    assert changed["estimatedBiomassKg"] == 120.25
    assert changed["aeratorStatus"] == "off"
    assert changed["aeratorStatusSource"] == "manual_report"
    assert datetime.fromisoformat(changed["lastFeedingAt"]) == feeding_at
    assert changed["updatedAt"] is not None
    updated = http.patch(
        ROOT + "/context", headers=manager(), json={"estimatedBiomassKg": 150}
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["cultureStage"] == "pembesaran"
    assert updated.json()["aeratorStatus"] == "off"
    assert updated.json()["estimatedBiomassKg"] == 150
    with Session(engine) as db:
        assert db.get(PondContext, "P001").aerator_status_source == "manual_report"
        assert len(db.scalars(select(PondContext)).all()) == 1


def test_context_supports_clear_and_commodity_update(context):
    http, _ = context
    assert http.patch(
        ROOT + "/context", headers=manager(),
        json={"commodity": "ikan_nila", "cultureStage": "pendederan"},
    ).status_code == 200
    cleared = http.patch(ROOT + "/context", headers=manager(), json={"cultureStage": None})
    assert cleared.status_code == 200
    assert cleared.json()["cultureStage"] is None
    assert cleared.json()["commodity"] == "ikan_nila"
    ponds = http.get("/api/v1/ponds", headers=operator()).json()["ponds"]
    assert ponds[0]["commodity"] == "ikan_nila"


def test_context_rejects_bad_updates_without_partial_persistence(context):
    http, engine = context
    for bad in [
        {},
        {"estimatedBiomassKg": -1},
        {"cultureStage": "  "},
        {"lastFeedingAt": "2026-11-14T08:00:00"},
        {"lastFeedingAt": "2099-01-01T08:00:00+07:00"},
        {"aeratorStatus": None},
        {"aeratorStatus": "executed"},
        {"unexpected": "field"},
    ]:
        result = http.patch(ROOT + "/context", headers=manager(), json=bad)
        assert result.status_code == 422, (bad, result.text)
    assert culture_context(http)["updatedAt"] is None
    with Session(engine) as db:
        assert db.get(PondContext, "P001") is None


def test_context_wrong_pond_and_inactive_pond(context):
    http, engine = context
    assert http.get("/api/v1/ponds/P999/context", headers=operator()).status_code == 404
    assert http.patch(
        "/api/v1/ponds/P999/context", headers=manager(), json={"cultureStage": "x"}
    ).status_code == 404
    with Session(engine) as db:
        db.get(Pond, "P001").is_active = False
        db.commit()
    assert http.patch(ROOT + "/context", headers=manager(), json={"cultureStage": "x"}).status_code == 409
    assert culture_context(http)["aeratorStatus"] == "unknown"
