from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.dependencies import get_db
from app.db import Base
from app.main import app
from app.models import (
    ActionEvent,
    Aerator,
    AeratorCommand,
    AeratorCommandEvent,
    Pond,
    TreatmentAction,
)
from app.scripts.seed_demo import seed_demo

MANAGER_KEY = "aerator-manager-development-key-123456"
OPERATOR_KEY = "aerator-operator-development-key-123456"
ROOT = "/api/v1/ponds/P001/aerators/AER-001"


@pytest.fixture
def context(monkeypatch):
    monkeypatch.setenv("NITRA_MANAGER_API_KEY", MANAGER_KEY)
    monkeypatch.setenv("NITRA_OPERATOR_API_KEY", OPERATOR_KEY)
    monkeypatch.setenv("NITRA_AERATOR_COMMAND_TTL_SECONDS", "300")
    engine = create_engine(
        "sqlite+pysqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, record):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    with Session(engine) as db:
        seed_demo(db)
        db.add(Pond(id="P002", name="Kolam B"))
        db.flush()
        db.add(Aerator(id="AER-002", pond_id="P002", name="Other aerator"))
        db.add(Aerator(id="AER-OFF", pond_id="P001", name="Inactive aerator", is_active=False))
        db.commit()

    def override_get_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, engine
    app.dependency_overrides.clear()
    engine.dispose()


def manager():
    return {"X-Manager-Key": MANAGER_KEY}


def operator():
    return {"X-Operator-Key": OPERATOR_KEY}


def queue(http, *, target="on", reason="Manager requests aeration", headers=None, **fields):
    body = {"targetState": target, "reason": reason, **fields}
    return http.post(ROOT + "/commands", headers=headers or manager(), json=body)


def read_command(http, command_id, *, path=ROOT):
    return http.get(f"{path}/commands/{command_id}", headers=operator())


def test_unconnected_demo_status_is_unknown_not_executed(context):
    http, _ = context
    result = http.get(ROOT + "/status", headers=operator())
    assert result.status_code == 200, result.text
    assert result.json() == {
        "aeratorId": "AER-001",
        "connectionStatus": "unknown",
        "reportedState": "unknown",
        "lastReportedAt": None,
        "confirmationLevel": "unavailable",
        "physicalStateVerified": False,
        "isActive": True,
        "latestCommand": None,
        "recentCommands": [],
    }



def test_manual_context_report_does_not_verify_controller_state(context):
    http, engine = context
    report = http.patch(
        "/api/v1/ponds/P001/context",
        headers=manager(),
        json={"aeratorStatus": "on"},
    )
    assert report.status_code == 200
    assert report.json()["aeratorStatusSource"] == "manual_report"
    status = http.get(ROOT + "/status", headers=operator()).json()
    assert status["reportedState"] == "unknown"
    assert status["physicalStateVerified"] is False
    with Session(engine) as db:
        assert db.scalars(select(AeratorCommand)).all() == []


def test_request_creates_queued_command_with_audit_but_no_physical_claim(context):
    http, engine = context
    result = queue(http)
    assert result.status_code == 202, result.text
    accepted = result.json()
    assert accepted["targetState"] == "on"
    assert accepted["commandStatus"] == "queued"
    command = read_command(http, accepted["commandId"])
    assert command.status_code == 200
    data = command.json()
    assert data["commandStatus"] == "queued"
    assert data["confirmationLevel"] == "unavailable"
    assert data["expiresAt"] is not None
    assert http.get(ROOT + "/status", headers=operator()).json()["reportedState"] == "unknown"
    with Session(engine) as db:
        events = list(db.scalars(select(AeratorCommandEvent)))
        assert len(events) == 1
        assert events[0].actor_role == "manager_key"
        assert events[0].status == "queued"
        assert db.scalar(select(AeratorCommand)).command_status == "queued"


def test_manager_only_write_and_operator_only_read(context):
    http, _ = context
    assert queue(http, headers=operator()).status_code == 401
    assert queue(http, headers={"X-Manager-Key": "wrong"}).status_code == 401
    assert http.post(ROOT + "/commands", json={"targetState": "on", "reason": "x"}).status_code == 401
    assert http.get(ROOT + "/status").status_code == 401
    assert http.get(ROOT + "/status", headers=manager()).status_code == 401
    result = queue(http)
    assert result.status_code == 202
    assert read_command(http, result.json()["commandId"]).status_code == 200
    assert http.get(ROOT + f"/commands/{result.json()['commandId']}").status_code == 401


def test_invalid_command_payload_rejected_without_side_effects(context):
    http, engine = context
    for body in (
        {"targetState": "auto", "reason": "turn it on"},
        {"targetState": "on"},
        {"targetState": "on", "reason": "  "},
        {"targetState": "on", "reason": "x", "unexpected": True},
        {"targetState": "on", "reason": "x", "relatedActionId": ""},
    ):
        result = http.post(ROOT + "/commands", headers=manager(), json=body)
        assert result.status_code == 422, (body, result.text)
    with Session(engine) as db:
        assert not db.scalars(select(AeratorCommand)).all()


def test_duplicate_command_is_rejected_until_previous_is_terminal(context):
    http, engine = context
    assert queue(http).status_code == 202
    second = queue(http, target="off")
    assert second.status_code == 409
    with Session(engine) as db:
        assert len(db.scalars(select(AeratorCommand)).all()) == 1


def test_idempotency_retry_returns_same_command_without_extra_audit(context):
    http, engine = context
    headers = {**manager(), "Idempotency-Key": "retry-on-00001"}
    first = queue(http, headers=headers)
    second = queue(http, headers=headers)
    assert first.status_code == second.status_code == 202
    assert first.json()["commandId"] == second.json()["commandId"]
    assert queue(http, target="off", headers=headers).status_code == 409
    assert queue(http, reason="Different reason", headers=headers).status_code == 409
    with Session(engine) as db:
        assert len(db.scalars(select(AeratorCommand)).all()) == 1
        assert len(db.scalars(select(AeratorCommandEvent)).all()) == 1


def test_command_expires_and_can_be_replaced_without_claiming_execution(context):
    http, engine = context
    first = queue(http, headers={**manager(), "Idempotency-Key": "first-0001"})
    command_id = first.json()["commandId"]
    with Session(engine) as db:
        command = db.get(AeratorCommand, command_id)
        command.created_at = datetime.now(timezone.utc) - timedelta(minutes=10)
        command.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
    result = read_command(http, command_id)
    assert result.status_code == 200, result.text
    assert result.json()["commandStatus"] == "expired"
    assert result.json()["confirmationLevel"] == "unavailable"
    assert queue(http, target="off", reason="Stop only if device is connected").status_code == 202
    retry = queue(http, headers={**manager(), "Idempotency-Key": "first-0001"})
    assert retry.status_code == 202
    assert retry.json()["commandId"] == command_id
    assert retry.json()["commandStatus"] == "expired"
    with Session(engine) as db:
        history = list(db.scalars(select(AeratorCommandEvent).where(AeratorCommandEvent.command_id == command_id)))
        assert [(event.status, event.actor_role) for event in history] == [
            ("queued", "manager_key"), ("expired", "system")
        ]


def test_wrong_pond_missing_aerator_and_inactive_rejected(context):
    http, _ = context
    assert http.get(ROOT.replace("P001", "P999") + "/status", headers=operator()).status_code == 404
    assert http.get(ROOT.replace("AER-001", "AER-999") + "/status", headers=operator()).status_code == 404
    assert http.get(ROOT.replace("AER-001", "AER-002") + "/status", headers=operator()).status_code == 404
    assert http.post(ROOT.replace("AER-001", "AER-002") + "/commands", headers=manager(), json={"targetState": "on", "reason": "test"}).status_code == 404
    assert http.post(ROOT.replace("AER-001", "AER-OFF") + "/commands", headers=manager(), json={"targetState": "on", "reason": "test"}).status_code == 409


def test_closed_pond_refuses_command(context):
    http, engine = context
    with Session(engine) as db:
        db.get(Pond, "P001").is_active = False
        db.commit()
    assert queue(http).status_code == 409


def test_action_link_is_audited_without_updating_treatment_status(context):
    http, engine = context
    action = http.post(
        "/api/v1/ponds/P001/actions", headers=manager(),
        json={"decisionType": "evaluate_aeration", "actionType": "aeration", "assigneeId": "PET-1"},
    )
    assert action.status_code == 201, action.text
    action_id = action.json()["actionId"]
    result = queue(http, relatedActionId=action_id)
    assert result.status_code == 202, result.text
    command = read_command(http, result.json()["commandId"])
    assert command.json()["relatedActionId"] == action_id
    with Session(engine) as db:
        related = db.get(TreatmentAction, action_id)
        assert related.status == "assigned"
        assert related.aerator_command_id == result.json()["commandId"]
        assert related.aerator_id == "AER-001"
        events = list(db.scalars(select(ActionEvent).where(ActionEvent.action_id == action_id)))
        assert len(events) == 2
        assert events[-1].actor_role == "manager_key"


def test_cross_pond_action_reference_is_rejected(context):
    http, engine = context
    with Session(engine) as db:
        act = TreatmentAction(
            pond_id="P002", decision_type="evaluate_aeration", status="pending"
        )
        db.add(act)
        db.commit()
        action_id = act.id
    assert queue(http, relatedActionId=action_id).status_code == 422
    with Session(engine) as db:
        assert not db.scalars(select(AeratorCommand)).all()


def test_terminal_action_reference_rejected(context):
    http, engine = context
    with Session(engine) as db:
        act = TreatmentAction(
            pond_id="P001", decision_type="evaluate_aeration", status="completed"
        )
        db.add(act)
        db.commit()
        action_id = act.id
    assert queue(http, relatedActionId=action_id).status_code == 409


def test_command_cannot_be_read_with_wrong_aerator_or_pond(context):
    http, _ = context
    command_id = queue(http).json()["commandId"]
    assert read_command(http, command_id, path=ROOT.replace("AER-001", "AER-002")).status_code == 404
    assert read_command(http, command_id, path=ROOT.replace("P001", "P999")).status_code == 404
    assert read_command(http, "does-not-exist").status_code == 404


def test_invalid_ttl_does_not_enqueue_command(context, monkeypatch):
    http, engine = context
    for value in ("abc", "0", "3601"):
        monkeypatch.setenv("NITRA_AERATOR_COMMAND_TTL_SECONDS", value)
        assert queue(http).status_code == 503
    with Session(engine) as db:
        assert not db.scalars(select(AeratorCommand)).all()


def test_database_rejects_two_outstanding_commands_even_if_service_bypassed(context):
    _, engine = context
    now = datetime.now(timezone.utc)
    with Session(engine) as db:
        db.add(
            AeratorCommand(
                pond_id="P001", aerator_id="AER-001", target_state="on", reason="one",
                command_status="queued", created_at=now, expires_at=now + timedelta(minutes=5),
            )
        )
        db.commit()
    with Session(engine) as db:
        db.add(
            AeratorCommand(
                pond_id="P001", aerator_id="AER-001", target_state="off", reason="two",
                command_status="dispatched", created_at=now, expires_at=now + timedelta(minutes=5),
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
