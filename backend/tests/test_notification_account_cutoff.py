from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session
from test_auth_security import login, manager, operator

from app.models import ActionEvent, AeratorCommandEvent, Alert, AppUser, TreatmentAction

ROOT = "/api/v1/notifications"
AUTH = "/api/v1/auth"
COMMANDS = "/api/v1/ponds/P001/aerators/AER-001/commands"


def test_invited_operator_sees_new_and_active_alerts_only(context):
    http, engine = context
    mg = manager(http)
    old = datetime.now(timezone.utc) - timedelta(days=1)
    with Session(engine) as db:
        # Ensure more than one feed page of ineligible history exists.
        db.add_all(Alert(pond_id="P001", alert_type="actual", parameter_code="PH",
                         severity="warning", status="resolved", triggered_at=old)
                   for _ in range(105))
        active = Alert(pond_id="P001", alert_type="actual", parameter_code="DO",
                       severity="warning", status="active", triggered_at=old - timedelta(days=1))
        stale_demo = Alert(pond_id="P001", alert_type="predictive", parameter_code="DO",
                           severity="warning", status="active", triggered_at=old)
        db.add_all([active, stale_demo])
        db.commit()
        active_id = f"alert:{active.id}"
        stale_id = f"alert:{stale_demo.id}"
        old_id = f"alert:{db.scalar(select(Alert.id).where(Alert.status == 'resolved'))}"
    invitation = http.post(AUTH + "/invitations", headers=mg)
    assert invitation.status_code == 201, invitation.text
    password = "NewOperatorPassword123!"
    registered = http.post(AUTH + "/register", json={
        "username": "newoperator", "password": password,
        "invitationCode": invitation.json()["invitationCode"],
    })
    assert registered.status_code == 201, registered.text
    auth = login(http, "newoperator", password)
    assert auth.status_code == 200, auth.text
    headers = {"Authorization": f"Bearer {auth.json()['accessToken']}"}
    with Session(engine) as db:
        new = Alert(pond_id="P001", alert_type="actual", parameter_code="TEMPERATURE",
                    severity="warning", status="resolved", triggered_at=datetime.now(timezone.utc))
        db.add(new)
        db.commit()
        new_id = f"alert:{new.id}"
    for path in (ROOT, ROOT + "?kind=alert"):
        response = http.get(path, headers=headers)
        assert response.status_code == 200, response.text
        feed = response.json()
        assert {item["notificationId"] for item in feed["notifications"]} == {active_id, new_id}
        assert feed["unreadCount"] == 2
    for hidden in (old_id, stale_id):
        assert http.post(ROOT + "/read", headers=headers,
                         json={"notificationIds": [hidden]}).status_code == 404
    assert http.post(ROOT + "/read", headers=headers,
                     json={"notificationIds": [active_id]}).status_code == 204
    assert http.get(ROOT, headers=headers).json()["unreadCount"] == 1
    with Session(engine) as db:
        assert db.get(Alert, old_id.split(":")[1]) is not None
        assert db.get(Alert, stale_id.split(":")[1]).status == "active"


def test_command_cutoff_is_event_based_and_read_receipts_remain_scoped(context):
    http, engine = context
    mg, op = manager(http), operator(http)
    command = http.post(COMMANDS, headers=op, json={"targetState": "on", "reason": "Check"})
    assert command.status_code == 202, command.text
    with Session(engine) as db:
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=1)
        admin = db.scalar(select(AppUser).where(AppUser.username == "admin"))
        worker = db.scalar(select(AppUser).where(AppUser.username == "petugas"))
        admin.created_at = cutoff
        worker.created_at = cutoff - timedelta(days=1)
        queued = db.scalar(select(AeratorCommandEvent))
        queued.created_at = cutoff - timedelta(minutes=1)
        db.add(AeratorCommandEvent(command_id=queued.command_id, status="dispatched",
                                   actor_role="controller", created_at=cutoff))
        db.commit()
        old_id = f"command:{queued.id}"
    for headers, expected in ((mg, {"dispatched"}), (op, {"queued", "dispatched"})):
        result = http.get(ROOT + "?kind=command", headers=headers).json()
        assert {item["commandStatus"] for item in result["notifications"]} == expected
    assert http.post(ROOT + "/read", headers=mg,
                     json={"notificationIds": [old_id]}).status_code == 404
    assert http.post(ROOT + "/read", headers=op,
                     json={"notificationIds": [old_id]}).status_code == 204


def test_treatment_cutoff_preserves_role_rules(context):
    http, engine = context
    mg, op = manager(http), operator(http)
    with Session(engine) as db:
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=1)
        admin = db.scalar(select(AppUser).where(AppUser.username == "admin"))
        worker = db.scalar(select(AppUser).where(AppUser.username == "petugas"))
        admin.created_at = worker.created_at = cutoff
        ids = {}
        for label, when in (("old", cutoff - timedelta(days=1)), ("new", cutoff)):
            assigned = TreatmentAction(pond_id="P001", decision_type="field_check", action_type="recheck",
                                       status="assigned", assignee_id=worker.id)
            completed = TreatmentAction(pond_id="P001", decision_type="recheck_first",
                                        action_type="recheck", status="completed")
            db.add_all([assigned, completed])
            db.flush()
            assignment = ActionEvent(action_id=assigned.id, event_type="created", status="assigned",
                                     actor_role="manager", actor_user_id=admin.id, created_at=when)
            completion = ActionEvent(action_id=completed.id, event_type="updated", status="completed",
                                     actor_role="operator", actor_user_id=worker.id, created_at=when)
            db.add_all([assignment, completion])
            db.flush()
            ids[label] = (f"treatment:{assignment.id}", f"treatment:{completion.id}")
        db.commit()
    for headers, index in ((op, 0), (mg, 1)):
        result = http.get(ROOT + "?kind=treatment", headers=headers).json()
        assert [item["notificationId"] for item in result["notifications"]] == [ids["new"][index]]
        assert http.post(ROOT + "/read", headers=headers,
                         json={"notificationIds": [ids["old"][index]]}).status_code == 404
        assert http.post(ROOT + "/read", headers=headers,
                         json={"notificationIds": [ids["new"][1 - index]]}).status_code == 404
        assert http.post(ROOT + "/read", headers=headers,
                         json={"notificationIds": [ids["new"][index]]}).status_code == 204
