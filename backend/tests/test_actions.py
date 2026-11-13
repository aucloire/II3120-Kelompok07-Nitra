from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.dependencies import get_db
from app.db import Base
from app.main import app
from app.models import ActionEvent, Pond, TreatmentAction
from app.scripts.seed_demo import seed_demo

INGEST_KEY = "m2e-development-ingest-key-only-12345"
OPERATOR_KEY = "m2e-development-operator-key-only-12345"
MANAGER_KEY = "m2e-development-manager-key-only-12345"
ROOT = "/api/v1/ponds/P001"


@pytest.fixture
def context(monkeypatch):
    monkeypatch.setenv("NITRA_INGEST_API_KEY", INGEST_KEY)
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


def manager(http):
    return {"X-Manager-Key": MANAGER_KEY}


def operator(http):
    return {"X-Operator-Key": OPERATOR_KEY}


def make_action(http, **changes):
    body = {
        "decisionType": "recheck_first", "actionType": "recheck", "assigneeId": "PET-002"
    }
    body.update(changes)
    return http.post(ROOT + "/actions", headers=manager(http), json=body)


def history(http, params=None):
    r = http.get(ROOT + "/actions", headers=operator(http), params=params)
    assert r.status_code == 200, r.text
    return r.json()["actions"]


def ingest(http, pond="P001", value=3.0, recorded_at=None):
    response = http.post(
        f"/api/v1/ponds/{pond}/readings",
        headers={"X-Device-Key": INGEST_KEY},
        json={
            "sourceType": "simulation", "sourceIdentifier": "SIM-M2E",
            "recordedAt": (recorded_at or datetime.now(timezone.utc)).isoformat(),
            "measurements": [{"parameterCode": "DO", "value": value, "unit": "mg/L"}],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["readingId"]


def alert_for_low_do(http):
    patch = http.patch(
        ROOT + "/thresholds", headers=manager(http),
        json={"thresholds": [{"parameterCode": "DO", "minValue": 4.0}]},
    )
    assert patch.status_code == 200, patch.text
    reading_id = ingest(http, value=3.0)
    response = http.get(ROOT + "/alerts", headers=operator(http))
    assert response.status_code == 200
    return response.json()["alerts"][0]["alertId"], reading_id


def test_create_and_history_preserve_d2_contract_and_audit(context):
    http, engine = context
    result = make_action(http, notes="Recheck DO before aeration")
    assert result.status_code == 201, result.text
    created = result.json()
    assert created["decisionType"] == "recheck_first"
    assert created["actionType"] == "recheck"
    assert created["assigneeId"] == "PET-002"
    assert created["status"] == "assigned"
    actions = history(http)
    assert len(actions) == 1
    assert actions[0]["actionId"] == created["actionId"]
    assert actions[0]["events"][0]["actorRole"] == "manager_key"
    with Session(engine) as db:
        assert db.scalar(select(TreatmentAction)).status == "assigned"
        assert db.scalar(select(ActionEvent)).status == "assigned"


def test_unassigned_decision_is_recorded_as_pending(context):
    http, _ = context
    response = make_action(http, assigneeId=None, actionType=None)
    assert response.status_code == 201
    assert response.json()["status"] == "pending"


def test_manager_auth_is_required_for_decision(context):
    http, _ = context
    body = {"decisionType": "recheck_first", "actionType": "recheck"}
    assert http.post(ROOT + "/actions", json=body).status_code == 401
    assert http.post(ROOT + "/actions", json=body, headers=operator(http)).status_code == 401
    assert make_action(http).status_code == 201


def test_operator_auth_required_for_progress_and_history(context):
    http, _ = context
    created = make_action(http).json()["actionId"]
    assert http.get(ROOT + "/actions").status_code == 401
    assert http.patch(ROOT + f"/actions/{created}", json={"status": "in_progress"}).status_code == 401
    assert http.patch(
        ROOT + f"/actions/{created}", headers=manager(http), json={"status": "in_progress"}
    ).status_code == 401


def test_status_lifecycle_and_terminal_state(context):
    http, _ = context
    action_id = make_action(http).json()["actionId"]
    progress = http.patch(
        ROOT + f"/actions/{action_id}", headers=operator(http),
        json={"status": "in_progress", "notes": "Checking water"},
    )
    assert progress.status_code == 200, progress.text
    assert progress.json()["status"] == "in_progress"
    finished = http.patch(
        ROOT + f"/actions/{action_id}", headers=operator(http),
        json={"status": "completed", "performedAt": datetime.now(timezone.utc).isoformat()},
    )
    assert finished.status_code == 200, finished.text
    assert finished.json()["evaluationStatus"] == "unavailable"
    row = history(http)[0]
    assert [event["status"] for event in row["events"]] == [
        "assigned", "in_progress", "completed"
    ]
    assert http.patch(
        ROOT + f"/actions/{action_id}", headers=operator(http),
        json={"status": "in_progress"},
    ).status_code == 409


def test_completed_without_performed_at_is_rejected(context):
    http, _ = context
    action_id = make_action(http).json()["actionId"]
    response = http.patch(
        ROOT + f"/actions/{action_id}", headers=operator(http),
        json={"status": "completed"},
    )
    assert response.status_code == 422
    assert history(http)[0]["status"] == "assigned"
    assert len(history(http)[0]["events"]) == 1


def test_invalid_update_or_status_transition_is_rejected(context):
    http, _ = context
    action_id = make_action(http).json()["actionId"]
    for payload, status in [
        ({}, 422),
        ({"status": "pending"}, 409),
        ({"performedAt": "2026-11-14T01:00:00"}, 422),
        ({"performedAt": "2099-01-01T01:00:00+00:00"}, 422),
        ({"invalidField": True}, 422),
    ]:
        result = http.patch(
            ROOT + f"/actions/{action_id}", headers=operator(http), json=payload
        )
        assert result.status_code == status, result.text


def test_action_reference_must_belong_to_same_pond(context):
    http, _ = context
    alert_id, _ = alert_for_low_do(http)
    wrong_alert = http.post(
        "/api/v1/ponds/P002/actions", headers=manager(http),
        json={"decisionType": "recheck_first", "alertId": alert_id},
    )
    assert wrong_alert.status_code == 422
    action_id = make_action(http, alertId=alert_id).json()["actionId"]
    other_reading = ingest(http, pond="P002", value=5.0)
    wrong_recheck = http.patch(
        ROOT + f"/actions/{action_id}", headers=operator(http),
        json={"status": "completed", "performedAt": datetime.now(timezone.utc).isoformat(),
              "recheckReadingId": other_reading},
    )
    assert wrong_recheck.status_code == 422
    assert history(http)[0]["status"] == "assigned"


def test_evaluation_improved_with_valid_recheck(context):
    http, _ = context
    alert_id, _ = alert_for_low_do(http)
    action_id = make_action(http, alertId=alert_id).json()["actionId"]
    recheck = ingest(http, value=5.1)
    response = http.patch(
        ROOT + f"/actions/{action_id}", headers=operator(http),
        json={"status": "completed", "performedAt": datetime.now(timezone.utc).isoformat(),
              "recheckReadingId": recheck, "notes": "Recheck completed"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["evaluationStatus"] == "improved"
    row = history(http)[0]
    assert row["evaluationParameterCode"] == "DO"
    assert row["evaluationBeforeValue"] == 3.0
    assert row["evaluationAfterValue"] == 5.1
    assert row["events"][-1]["notes"] == "Recheck completed"


def test_evaluation_worsened_with_valid_recheck(context):
    http, _ = context
    alert_id, _ = alert_for_low_do(http)
    action_id = make_action(http, alertId=alert_id).json()["actionId"]
    recheck = ingest(http, value=2.3)
    response = http.patch(
        ROOT + f"/actions/{action_id}", headers=operator(http),
        json={"status": "completed", "performedAt": datetime.now(timezone.utc).isoformat(),
              "recheckReadingId": recheck},
    )
    assert response.status_code == 200, response.text
    assert response.json()["evaluationStatus"] == "worsened"


def test_invalid_recheck_cannot_claim_improvement(context):
    http, _ = context
    alert_id, _ = alert_for_low_do(http)
    action_id = make_action(http, alertId=alert_id).json()["actionId"]
    recheck = ingest(http, value=90.0)
    response = http.patch(
        ROOT + f"/actions/{action_id}", headers=operator(http),
        json={"status": "completed", "performedAt": datetime.now(timezone.utc).isoformat(),
              "recheckReadingId": recheck},
    )
    assert response.status_code == 200, response.text
    assert response.json()["evaluationStatus"] == "unavailable"
    assert history(http)[0]["evaluationAfterValue"] is None


def test_history_filtering_and_wrong_pond(context):
    http, _ = context
    make_action(http)
    make_action(http, assigneeId=None)
    assert len(history(http, {"status": "assigned"})) == 1
    assert len(history(http, {"status": "pending"})) == 1
    assert history(http, {"from": "2099-01-01T00:00:00+00:00"}) == []
    assert http.get(
        ROOT + "/actions", headers=operator(http), params={"from": "2026-11-14T00:00:00"}
    ).status_code == 422
    assert http.get(
        ROOT + "/actions", headers=operator(http),
        params={"from": "2026-11-14T00:00:00+00:00", "to": "2025-01-01T00:00:00+00:00"},
    ).status_code == 422
    assert http.get(
        "/api/v1/ponds/P999/actions", headers=operator(http)
    ).status_code == 404
    assert http.patch(
        ROOT + "/actions/missing", headers=operator(http), json={"notes": "x"}
    ).status_code == 404


def test_aerator_fields_are_only_recorded_not_executed(context):
    http, _ = context
    action_id = make_action(http, actionType="evaluate_aeration").json()["actionId"]
    result = http.patch(
        ROOT + f"/actions/{action_id}", headers=operator(http),
        json={"status": "in_progress", "aeratorId": "AER-001",
              "aeratorCommandId": "CMD-PLACEHOLDER"},
    )
    assert result.status_code == 200
    row = history(http)[0]
    assert row["aeratorId"] == "AER-001"
    assert row["aeratorCommandId"] == "CMD-PLACEHOLDER"
    assert row["evaluationStatus"] == "pending"
