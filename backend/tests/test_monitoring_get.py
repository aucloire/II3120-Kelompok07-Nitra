from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.dependencies import get_db
from app.db import Base
from app.main import app
from app.models import Threshold
from app.scripts.seed_demo import seed_demo

DEVICE_KEY = "test-ingest-key-only-not-for-production-12345"
OPERATOR_KEY = "test-operator-key-only-not-for-production-12345"
ROOT = "/api/v1/ponds/P001"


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


def ingest_headers():
    return {"X-Device-Key": DEVICE_KEY}


def payload(at=None, **measurements):
    at = at or datetime.now(timezone.utc)
    unit_map = {"DO": "mg/L", "PH": None, "TEMPERATURE": "°C", "SALINITY": "ppt"}
    return {
        "sourceType": "simulation",
        "sourceIdentifier": "SIM-LOCAL",
        "recordedAt": at.isoformat(),
        "measurements": [
            {"parameterCode": code, "value": value, "unit": unit_map[code]}
            for code, value in measurements.items()
        ],
    }


def upload(http, at=None, **measurements):
    response = http.post(ROOT + "/readings", json=payload(at, **measurements), headers=ingest_headers())
    assert response.status_code == 201, response.text
    return response.json()["readingId"]


def test_get_ponds_and_missing_parameters_are_explicit(client):
    http, _ = client
    response = http.get("/api/v1/ponds", headers=headers())
    assert response.status_code == 200
    assert response.json() == {
        "ponds": [{"pondId": "P001", "pondName": "Kolam A (Demo)", "commodity": "udang_vaname"}]
    }
    response = http.get(ROOT + "/readings/latest", headers=headers())
    assert response.status_code == 200
    data = response.json()
    assert data["pondId"] == "P001"
    assert [r["parameterCode"] for r in data["readings"]] == [
        "DO", "PH", "TEMPERATURE", "SALINITY"
    ]
    assert all(r["value"] is None for r in data["readings"])
    assert all(r["parameterStatus"] == "unavailable" for r in data["readings"])
    assert all(r["freshnessStatus"] == "unavailable" for r in data["readings"])


def test_latest_partial_and_threshold_status_without_fake_safe(client):
    http, engine = client
    with Session(engine) as db:
        db.add(Threshold(pond_id="P001", parameter_code="PH", min_value=7, max_value=8.5))
        db.add(Threshold(pond_id="P001", parameter_code="TEMPERATURE", min_value=24, max_value=30))
        db.commit()

    upload(http, PH=7.8, TEMPERATURE=30.7)
    response = http.get(ROOT + "/readings/latest", headers=headers())
    assert response.status_code == 200, response.text
    items = {r["parameterCode"]: r for r in response.json()["readings"]}
    assert items["PH"]["parameterStatus"] == "normal"
    assert items["TEMPERATURE"]["parameterStatus"] == "warning"
    assert items["PH"]["freshnessStatus"] == "fresh"
    assert items["DO"]["value"] is None
    assert items["SALINITY"]["parameterStatus"] == "unavailable"


def test_latest_invalid_is_not_replaced_with_older_safe_reading(client):
    http, engine = client
    with Session(engine) as db:
        db.add(Threshold(pond_id="P001", parameter_code="PH", min_value=6, max_value=9))
        db.add(Threshold(pond_id="P001", parameter_code="TEMPERATURE", min_value=20, max_value=35))
        db.commit()

    now = datetime.now(timezone.utc)
    upload(http, at=now - timedelta(minutes=3), PH=7.8)
    upload(http, at=now - timedelta(minutes=1), PH=18, TEMPERATURE=28)
    data = http.get(ROOT + "/readings/latest", headers=headers()).json()
    items = {r["parameterCode"]: r for r in data["readings"]}
    assert items["PH"]["value"] == 18
    assert items["PH"]["validationStatus"] == "invalid"
    assert items["PH"]["parameterStatus"] == "unavailable"
    assert items["TEMPERATURE"]["validationStatus"] == "valid"
    assert items["TEMPERATURE"]["parameterStatus"] == "normal"


def test_stale_measurement_never_becomes_normal(client, monkeypatch):
    http, engine = client
    monkeypatch.setenv("NITRA_READING_MAX_AGE_MINUTES", "30")
    with Session(engine) as db:
        db.add(Threshold(pond_id="P001", parameter_code="DO", min_value=4))
        db.commit()
    upload(http, at=datetime.now(timezone.utc) - timedelta(hours=3), DO=6)
    data = http.get(ROOT + "/readings/latest", headers=headers()).json()
    do = next(row for row in data["readings"] if row["parameterCode"] == "DO")
    assert do["validationStatus"] == "valid"
    assert do["freshnessStatus"] == "stale"
    assert do["parameterStatus"] == "unavailable"


def test_history_filters_and_limit(client):
    http, _ = client
    now = datetime.now(timezone.utc)
    first = upload(http, at=now - timedelta(minutes=10), PH=7.2, DO=6.1)
    latest = upload(http, at=now - timedelta(minutes=2), PH=7.9)

    response = http.get(ROOT + "/readings", headers=headers())
    assert response.status_code == 200, response.text
    assert len(response.json()["readings"]) == 3

    response = http.get(
        ROOT + "/readings",
        params={"parameterCode": "PH", "limit": 1},
        headers=headers(),
    )
    assert response.status_code == 200
    assert response.json()["readings"][0]["readingId"] == latest
    assert len(response.json()["readings"]) == 1

    response = http.get(
        ROOT + "/readings",
        params={
            "from": (now - timedelta(minutes=11)).isoformat(),
            "to": (now - timedelta(minutes=5)).isoformat(),
        },
        headers=headers(),
    )
    assert response.status_code == 200
    assert {r["readingId"] for r in response.json()["readings"]} == {first}


def test_read_auth_and_invalid_filters(client, monkeypatch):
    http, _ = client
    assert http.get("/api/v1/ponds").status_code == 401
    assert http.get(ROOT + "/readings/latest").status_code == 401
    assert http.get(ROOT + "/readings", headers=ingest_headers()).status_code == 401
    assert http.get("/api/v1/ponds/P999/readings/latest", headers=headers()).status_code == 404
    assert http.get("/api/v1/ponds/P999/readings", headers=headers()).status_code == 404
    assert http.get(ROOT + "/readings", params={"limit": 0}, headers=headers()).status_code == 422
    assert http.get(ROOT + "/readings", params={"parameterCode": "OTHER"}, headers=headers()).status_code == 422
    assert http.get(ROOT + "/readings", params={"from": "2026-11-14T08:00:00"}, headers=headers()).status_code == 422
    assert http.get(
        ROOT + "/readings",
        params={"from": "2026-11-14T09:00:00+07:00", "to": "2026-11-14T08:00:00+07:00"},
        headers=headers(),
    ).status_code == 422
    monkeypatch.delenv("NITRA_OPERATOR_API_KEY")
    assert http.get("/api/v1/ponds", headers=headers()).status_code == 503


def test_history_includes_traceable_source_identity(client):
    http, _ = client
    now = datetime.now(timezone.utc)
    simulation_reading = upload(http, at=now - timedelta(minutes=2), DO=5.2)
    iot_payload = payload(at=now - timedelta(minutes=1), DO=5.6)
    iot_payload["sourceType"] = "iot"
    iot_payload.pop("sourceIdentifier")
    iot_payload["deviceId"] = "SEN-001"
    iot_response = http.post(ROOT + "/readings", json=iot_payload, headers=ingest_headers())
    assert iot_response.status_code == 201, iot_response.text

    response = http.get(ROOT + "/readings", params={"parameterCode": "DO"}, headers=headers())
    assert response.status_code == 200, response.text
    rows = {row["readingId"]: row for row in response.json()["readings"]}
    assert rows[simulation_reading]["sourceType"] == "simulation"
    assert rows[simulation_reading]["sourceIdentifier"] == "SIM-LOCAL"
    assert rows[simulation_reading]["deviceId"] is None
    iot_row = rows[iot_response.json()["readingId"]]
    assert iot_row["sourceType"] == "iot"
    assert iot_row["deviceId"] == "SEN-001"
    assert iot_row["sourceIdentifier"] is None


def test_history_identity_remains_operator_protected(client):
    http, _ = client
    upload(http, DO=5.5)
    assert http.get(ROOT + "/readings").status_code == 401
    assert http.get(ROOT + "/readings", headers=ingest_headers()).status_code == 401
