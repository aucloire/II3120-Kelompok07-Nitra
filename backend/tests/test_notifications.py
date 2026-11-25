from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models import AeratorCommand, Alert
from test_auth_security import context, manager, operator

ROOT = "/api/v1/notifications"
COMMANDS = "/api/v1/ponds/P001/aerators/AER-001/commands"


def test_command_notifications_and_read_receipts_are_per_user(context):
    http, _ = context
    op = operator(http)
    mg = manager(http)
    command = http.post(COMMANDS, headers=op, json={"targetState": "on", "reason": "Oxygen check"})
    assert command.status_code == 202, command.text
    for headers in (op, mg):
        result = http.get(ROOT, headers=headers).json()
        item = result["notifications"][0]
        assert result["unreadCount"] == 1
        assert item["commandId"] == command.json()["commandId"]
        assert item["requestedBy"] == "petugas"
        assert item["requesterRole"] == "operator"
        assert item["commandStatus"] == "queued"
    body = {"notificationIds": [item["notificationId"]]}
    assert http.post(ROOT + "/read", headers=mg, json=body).status_code == 204
    assert http.post(ROOT + "/read", headers=mg, json=body).status_code == 204
    assert http.get(ROOT, headers=manager(http)).json()["unreadCount"] == 0
    assert http.get(ROOT, headers=op).json()["unreadCount"] == 1


def test_operator_cannot_mark_another_users_command(context):
    http, _ = context
    mg, op = manager(http), operator(http)
    assert http.post(COMMANDS, headers=mg, json={"targetState": "on", "reason": "Manager command"}).status_code == 202
    item = http.get(ROOT, headers=mg).json()["notifications"][0]
    assert http.get(ROOT, headers=op).json()["notifications"] == []
    assert http.post(ROOT + "/read", headers=op, json={"notificationIds": [item["notificationId"]]}).status_code == 404
    assert http.get(ROOT).status_code == 401
    assert http.post(ROOT + "/read", json={"notificationIds": [item["notificationId"]]}).status_code == 401


def test_alerts_and_terminal_command_events_are_distinct(context):
    http, engine = context
    op, mg = operator(http), manager(http)
    command = http.post(COMMANDS, headers=op, json={"targetState": "on", "reason": "Check"}).json()
    with Session(engine) as db:
        now = datetime.now(timezone.utc)
        row = db.get(AeratorCommand, command["commandId"])
        row.created_at = now - timedelta(minutes=10)
        row.expires_at = now - timedelta(seconds=1)
        db.add(Alert(pond_id="P001", alert_type="actual", parameter_code="DO", severity="warning", status="active"))
        db.commit()
    assert http.get(COMMANDS.removesuffix("/commands") + "/status", headers=mg).status_code == 200
    items = http.get(ROOT, headers=mg).json()["notifications"]
    assert {item["commandStatus"] for item in items if item["kind"] == "command"} == {"queued", "expired"}
    assert any(item["kind"] == "alert" and item["parameterCode"] == "DO" for item in items)
    assert len(http.get(ROOT + "?kind=command", headers=mg).json()["notifications"]) == 2
    assert len(http.get(ROOT + "?kind=alert", headers=op).json()["notifications"]) == 1
