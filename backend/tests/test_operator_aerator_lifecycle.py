from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ActionEvent, AeratorCommand, AeratorCommandEvent, TreatmentAction
from test_auth_security import context, manager, operator

ROOT = "/api/v1/ponds/P001/aerators/AER-001"


def test_operator_confirmation_is_atomic_and_idempotent(context):
    http, engine = context
    headers = {**operator(http), "Idempotency-Key": "operator-request-0001"}
    body = {"targetState": "on", "reason": "Respond to oxygen warning", "logDecision": True}
    first = http.post(ROOT + "/commands", headers=headers, json=body)
    assert first.status_code == 202, first.text
    replay = http.post(ROOT + "/commands", headers=headers, json=body)
    assert replay.status_code == 202, replay.text
    command_id = first.json()["commandId"]
    assert replay.json()["commandId"] == command_id
    assert http.post(ROOT + "/commands", headers=operator(http), json={**body, "targetState": "off"}).status_code == 409
    assert http.post(ROOT + "/commands", headers={**manager(http), "Idempotency-Key": headers["Idempotency-Key"]}, json=body).status_code == 409
    status = http.get(ROOT + "/status", headers=manager(http)).json()
    latest = status["latestCommand"]
    assert latest["commandId"] == command_id
    assert latest["actor"]["username"] == "petugas"
    assert latest["actor"]["role"] == "operator"
    assert latest["reason"] == body["reason"]
    assert latest["commandStatus"] == "queued"
    assert status["reportedState"] == "unknown"
    assert status["physicalStateVerified"] is False
    with Session(engine) as db:
        assert len(list(db.scalars(select(AeratorCommand)))) == 1
        actions = list(db.scalars(select(TreatmentAction)))
        assert len(actions) == 1
        assert actions[0].id == latest["relatedActionId"]
        assert actions[0].status == "pending"
        assert actions[0].aerator_command_id == command_id
        assert all(event.actor_role == "operator" for event in db.scalars(select(ActionEvent)))
        assert db.scalar(select(AeratorCommandEvent)).actor_role == "operator"


def test_expiration_restores_history_and_operator_can_confirm_shutdown(context):
    http, engine = context
    headers = operator(http)
    body = {"targetState": "on", "reason": "Start aeration", "logDecision": True}
    first = http.post(ROOT + "/commands", headers=headers, json=body).json()
    with Session(engine) as db:
        command = db.get(AeratorCommand, first["commandId"])
        command.created_at = datetime.now(timezone.utc) - timedelta(minutes=10)
        command.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
    status = http.get(ROOT + "/status", headers=manager(http)).json()
    assert status["latestCommand"]["commandStatus"] == "expired"
    assert status["physicalStateVerified"] is False
    second = http.post(ROOT + "/commands", headers=headers, json={**body, "targetState": "off", "reason": "Confirmed safe to stop"})
    assert second.status_code == 202, second.text
    status = http.get(ROOT + "/status", headers=manager(http)).json()
    assert [command["commandStatus"] for command in status["recentCommands"]] == ["queued", "expired"]
    assert status["latestCommand"]["targetState"] == "off"
    assert status["reportedState"] == "unknown"
    with Session(engine) as db:
        action = db.get(TreatmentAction, status["latestCommand"]["relatedActionId"])
        assert action.action_type == "aeration_shutdown"
