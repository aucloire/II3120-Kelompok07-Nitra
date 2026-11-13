from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.dependencies import get_db
from app.db import Base
from app.main import app
from app.models import Pond, Threshold
from app.scripts.seed_demo import seed_demo

DEVICE_KEY = "test-ingest-key-only-not-for-production-12345"
OPERATOR_KEY = "test-operator-key-only-not-for-production-12345"
MANAGER_KEY = "test-manager-key-only-not-for-production-12345"
ROOT = "/api/v1/ponds/P001"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("NITRA_INGEST_API_KEY", DEVICE_KEY)
    monkeypatch.setenv("NITRA_OPERATOR_API_KEY", OPERATOR_KEY)
    monkeypatch.setenv("NITRA_MANAGER_API_KEY", MANAGER_KEY)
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

    def override_get_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as http:
        yield http, engine
    app.dependency_overrides.clear()
    engine.dispose()


def headers():
    return {"X-Operator-Key": OPERATOR_KEY}


def patch(http, *items):
    return http.patch(
        ROOT + "/thresholds",
        json={"thresholds": list(items)},
        headers={"X-Manager-Key": MANAGER_KEY},
    )


def reading(http, value, at=None):
    response = http.post(
        ROOT + "/readings",
        json={
            "sourceType": "simulation",
            "sourceIdentifier": "SIM-LOCAL",
            "recordedAt": (at or datetime.now(timezone.utc)).isoformat(),
            "measurements": [{"parameterCode": "PH", "value": value, "unit": None}],
        },
        headers={"X-Device-Key": DEVICE_KEY},
    )
    assert response.status_code == 201, response.text


def latest_ph(http):
    response = http.get(ROOT + "/readings/latest", headers=headers())
    assert response.status_code == 200, response.text
    return next(row for row in response.json()["readings"] if row["parameterCode"] == "PH")


def test_empty_thresholds_and_missing_pond(client):
    http, _ = client
    response = http.get(ROOT + "/thresholds", headers=headers())
    assert response.status_code == 200
    assert response.json() == {"pondId": "P001", "thresholds": [], "updatedAt": None}
    assert http.get("/api/v1/ponds/P999/thresholds", headers=headers()).status_code == 404
    assert http.patch(
        "/api/v1/ponds/P999/thresholds",
        json={"thresholds": [{"parameterCode": "PH", "minValue": 7}]},
        headers={"X-Manager-Key": MANAGER_KEY},
    ).status_code == 404


def test_create_and_read_thresholds(client):
    http, engine = client
    response = patch(
        http,
        {"parameterCode": "DO", "minValue": 4.0},
        {"parameterCode": "PH", "minValue": 7.0, "maxValue": 8.5, "unit": None},
        {"parameterCode": "TEMPERATURE", "minValue": 26.0, "maxValue": 32.0},
        {"parameterCode": "SALINITY", "minValue": 15.0, "maxValue": 25.0},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["pondId"] == "P001"
    assert data["updatedAt"] is not None
    assert data["updatedBy"] is None
    assert len(data["thresholds"]) == 4
    assert data["thresholds"][2]["unit"] == "°C"

    response = http.get(ROOT + "/thresholds", headers=headers())
    assert response.status_code == 200
    assert len(response.json()["thresholds"]) == 4
    with Session(engine) as db:
        assert len(db.scalars(select(Threshold)).all()) == 4


def test_patch_changes_one_bound_and_retains_other_parameters(client):
    http, _ = client
    assert (
        patch(http, {"parameterCode": "DO", "minValue": 4.0, "maxValue": 10.0}).status_code
        == 200
    )
    assert patch(http, {"parameterCode": "PH", "minValue": 7.0, "maxValue": 8.5}).status_code == 200
    response = patch(http, {"parameterCode": "DO", "minValue": 4.2})
    assert response.status_code == 200, response.text
    assert response.json()["thresholds"] == [
        {"parameterCode": "DO", "minValue": 4.2, "maxValue": 10.0, "unit": "mg/L"}
    ]
    thresholds = http.get(ROOT + "/thresholds", headers=headers()).json()["thresholds"]
    assert len(thresholds) == 2
    assert thresholds[1]["parameterCode"] == "PH"


def test_null_removal_and_last_bound_rejection(client):
    http, _ = client
    assert patch(http, {"parameterCode": "PH", "minValue": 7.0, "maxValue": 9.0}).status_code == 200
    response = patch(http, {"parameterCode": "PH", "maxValue": None})
    assert response.status_code == 200, response.text
    assert response.json()["thresholds"][0]["maxValue"] is None
    assert patch(http, {"parameterCode": "PH", "minValue": None}).status_code == 422
    saved = http.get(ROOT + "/thresholds", headers=headers()).json()["thresholds"][0]
    assert saved["minValue"] == 7.0
    assert saved["maxValue"] is None


def test_invalid_payload_rejected_and_atomic(client):
    http, _ = client
    failures = [
        [{"parameterCode": "PH", "minValue": 9, "maxValue": 7}],
        [{"parameterCode": "PH", "minValue": -1}],
        [{"parameterCode": "PH", "minValue": 7, "unit": "mg/L"}],
        [{"parameterCode": "PH", "minValue": 7}, {"parameterCode": "PH", "maxValue": 9}],
        [{"parameterCode": "PH", "unit": None}],
        [{"parameterCode": "OTHER", "minValue": 7}],
        [{"parameterCode": "DO", "minValue": None}],
    ]
    for items in failures:
        assert patch(http, *items).status_code == 422
    response = patch(
        http,
        {"parameterCode": "DO", "minValue": 4.0},
        {"parameterCode": "PH", "minValue": 9.0, "maxValue": 7.0},
    )
    assert response.status_code == 422
    assert http.get(ROOT + "/thresholds", headers=headers()).json()["thresholds"] == []


def test_cross_existing_bounds_and_inactive_pond(client):
    http, engine = client
    assert patch(http, {"parameterCode": "PH", "minValue": 7.0, "maxValue": 8.5}).status_code == 200
    assert patch(http, {"parameterCode": "PH", "minValue": 9.0}).status_code == 422
    with Session(engine) as db:
        pond = db.get(Pond, "P001")
        pond.is_active = False
        db.commit()
    assert patch(http, {"parameterCode": "PH", "minValue": 7.5}).status_code == 409


def test_authentication_for_reads_and_writes(client, monkeypatch):
    http, _ = client
    body = {"thresholds": [{"parameterCode": "PH", "minValue": 7}]}
    assert http.get(ROOT + "/thresholds").status_code == 401
    assert http.patch(ROOT + "/thresholds", json=body).status_code == 401
    assert http.patch(ROOT + "/thresholds", json=body, headers=headers()).status_code == 401
    assert (
        http.patch(ROOT + "/thresholds", json=body, headers={"X-Device-Key": DEVICE_KEY})
        .status_code == 401
    )
    monkeypatch.delenv("NITRA_MANAGER_API_KEY")
    assert (
        http.patch(ROOT + "/thresholds", json=body, headers={"X-Manager-Key": MANAGER_KEY})
        .status_code == 503
    )


def test_latest_assessment_tracks_threshold_updates(client):
    http, _ = client
    reading(http, 7.8)
    assert latest_ph(http)["parameterStatus"] == "unavailable"
    assert patch(http, {"parameterCode": "PH", "minValue": 7.0, "maxValue": 8.5}).status_code == 200
    assert latest_ph(http)["parameterStatus"] == "normal"
    assert patch(http, {"parameterCode": "PH", "maxValue": 7.5}).status_code == 200
    assert latest_ph(http)["parameterStatus"] == "warning"


def test_invalid_or_stale_never_becomes_normal(client, monkeypatch):
    http, _ = client
    assert patch(http, {"parameterCode": "PH", "minValue": 7.0, "maxValue": 8.5}).status_code == 200
    reading(http, 7.8, datetime.now(timezone.utc) - timedelta(hours=3))
    monkeypatch.setenv("NITRA_READING_MAX_AGE_MINUTES", "60")
    assert latest_ph(http)["parameterStatus"] == "unavailable"
    assert latest_ph(http)["freshnessStatus"] == "stale"
    reading(http, 18.0)
    result = latest_ph(http)
    assert result["validationStatus"] == "invalid"
    assert result["parameterStatus"] == "unavailable"
