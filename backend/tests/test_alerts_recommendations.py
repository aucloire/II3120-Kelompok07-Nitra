from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.dependencies import get_db
from app.db import Base
from app.main import app
from app.models import Alert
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
    monkeypatch.setenv("NITRA_READING_MAX_AGE_MINUTES", "60")
    engine = create_engine(
        "sqlite+pysqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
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


def configure(http, code="DO", minimum=4.0, maximum=None):
    body = {"parameterCode": code, "minValue": minimum}
    if maximum is not None:
        body["maxValue"] = maximum
    response = http.patch(
        ROOT + "/thresholds",
        headers={"X-Manager-Key": MANAGER_KEY},
        json={"thresholds": [body]},
    )
    assert response.status_code == 200, response.text


def send(http, items, timestamp=None, source="simulation"):
    timestamp = timestamp or datetime.now(timezone.utc)
    response = http.post(
        ROOT + "/readings",
        headers={"X-Device-Key": DEVICE_KEY},
        json={
            "sourceType": source,
            "sourceIdentifier": "SIM-LOCAL",
            "recordedAt": timestamp.isoformat(),
            "measurements": [
                {
                    "parameterCode": code,
                    "value": value,
                    "unit": {"DO": "mg/L", "PH": None, "TEMPERATURE": "°C", "SALINITY": "ppt"}[code],
                }
                for code, value in items.items()
            ],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def alerts(http, params=None):
    response = http.get(
        ROOT + "/alerts", headers={"X-Operator-Key": OPERATOR_KEY}, params=params
    )
    assert response.status_code == 200, response.text
    return response.json()["alerts"]


def recommendations(http):
    response = http.get(ROOT + "/recommendations", headers={"X-Operator-Key": OPERATOR_KEY})
    assert response.status_code == 200, response.text
    return response.json()["recommendations"]


def test_valid_outside_creates_actual_alert_with_snapshot_and_source(client):
    http, engine = client
    configure(http, minimum=4.0)
    result = send(http, {"DO": 3.2})
    active = alerts(http)
    assert len(active) == 1
    assert active[0]["alertType"] == "actual"
    assert active[0]["parameterCode"] == "DO"
    assert active[0]["severity"] == "warning"
    assert active[0]["sourceReference"]["readingId"] == result["readingId"]
    assert active[0]["sourceReference"]["sourceType"] == "simulation"
    with Session(engine) as db:
        saved = db.scalar(select(Alert))
        assert float(saved.min_value_snapshot) == 4.0
        assert saved.reading_id == result["readingId"]


def test_no_alert_without_threshold_or_if_normal(client):
    http, _ = client
    send(http, {"PH": 7.4})
    assert alerts(http) == []
    configure(http, "PH", 7.0, 8.5)
    send(http, {"PH": 7.4})
    assert alerts(http) == []
    assert recommendations(http) == []


def test_recommendations_never_control_aerator(client):
    http, _ = client
    configure(http)
    send(http, {"DO": 3.2})
    result = recommendations(http)
    assert {row["actionType"] for row in result} == {"recheck", "evaluate_aeration"}
    assert len({row["relatedAlertIds"][0] for row in result}) == 1
    assert all(row["status"] == "available" for row in result)
    assert {row["recommendationId"] for row in result} == {
        row["recommendationId"] for row in recommendations(http)
    }


def test_normal_new_reading_resolves_existing_alert(client):
    http, engine = client
    configure(http)
    send(http, {"DO": 3.1})
    send(http, {"DO": 5.5})
    assert alerts(http) == []
    assert len(alerts(http, {"status": "resolved"})) == 1
    assert recommendations(http) == []
    with Session(engine) as db:
        item = db.scalar(select(Alert))
        assert item.resolved_at is not None
        assert item.resolved_by_reading_id is not None


def test_repeated_outside_does_not_duplicate_and_can_reopen_after_resolution(client):
    http, _ = client
    configure(http)
    send(http, {"DO": 3.4})
    send(http, {"DO": 3.1})
    assert len(alerts(http)) == 1
    send(http, {"DO": 5.0})
    send(http, {"DO": 3.0})
    assert len(alerts(http)) == 1
    assert len(alerts(http, {"status": "all"})) == 2


def test_invalid_and_stale_values_never_trigger_or_resolve(client):
    http, _ = client
    configure(http)
    send(http, {"DO": 3.1})
    send(http, {"DO": 100.0})
    assert len(alerts(http)) == 1
    assert recommendations(http) == []
    send(http, {"DO": 5.0}, datetime.now(timezone.utc) - timedelta(hours=3))
    assert len(alerts(http)) == 1
    assert recommendations(http) == []


def test_partial_batches_preserve_independent_parameter_statuses(client):
    http, _ = client
    configure(http)
    configure(http, "PH", 7.0, 8.5)
    send(http, {"DO": 3.1, "PH": 18})
    assert {item["parameterCode"] for item in alerts(http)} == {"DO"}
    send(http, {"PH": 7.8})
    assert len(alerts(http)) == 1


def test_out_of_order_reading_does_not_override_newer_state(client):
    http, _ = client
    configure(http)
    now = datetime.now(timezone.utc)
    send(http, {"DO": 5.2}, now - timedelta(minutes=1))
    send(http, {"DO": 3.1}, now - timedelta(minutes=5))
    assert alerts(http) == []
    send(http, {"DO": 3.1}, now)
    assert len(alerts(http)) == 1
    send(http, {"DO": 5.2}, now - timedelta(minutes=2))
    assert len(alerts(http)) == 1


def test_filtering_and_access_control(client):
    http, _ = client
    configure(http)
    configure(http, "PH", 7.0, 8.5)
    send(http, {"DO": 3.0, "PH": 9.0})
    assert len(alerts(http, {"parameterCode": "DO"})) == 1
    assert len(alerts(http, {"type": "predictive"})) == 0
    assert len(alerts(http, {"status": "active", "limit": 1})) == 1
    assert alerts(http, {"from": "2099-01-01T00:00:00+00:00"}) == []
    assert http.get(ROOT + "/alerts").status_code == 401
    assert http.get(ROOT + "/recommendations").status_code == 401
    assert http.get(ROOT + "/alerts", headers={"X-Device-Key": DEVICE_KEY}).status_code == 401
    assert http.get(ROOT + "/alerts", headers={"X-Operator-Key": OPERATOR_KEY}, params={"from": "2026-11-14T00:00:00"}).status_code == 422
    assert http.get("/api/v1/ponds/P999/alerts", headers={"X-Operator-Key": OPERATOR_KEY}).status_code == 404
    assert http.get("/api/v1/ponds/P999/recommendations", headers={"X-Operator-Key": OPERATOR_KEY}).status_code == 404


def test_updated_threshold_does_not_rewrite_historical_alert(client):
    http, engine = client
    configure(http)
    send(http, {"DO": 3.4})
    configure(http, minimum=3.0)
    assert recommendations(http) == []
    with Session(engine) as db:
        item = db.scalar(select(Alert))
        assert float(item.min_value_snapshot) == 4.0
        assert item.status == "active"
