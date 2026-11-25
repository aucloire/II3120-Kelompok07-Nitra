from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import AppUser
from test_auth_security import context, manager, operator, login

ROOT = "/api/v1/ponds/P001"


def test_staff_directory_and_assignment(context):
    http, engine = context
    staff = http.get("/api/v1/staff/operators", headers=manager(http))
    assert staff.status_code == 200, staff.text
    person = next(item for item in staff.json() if item["username"] == "petugas")
    assert http.get("/api/v1/staff/operators", headers=operator(http)).status_code == 403
    assert http.get("/api/v1/staff/operators").status_code == 401
    body = {"decisionType": "field_check", "actionType": "recheck", "assigneeId": person["userId"]}
    assert http.post(ROOT + "/actions", headers=operator(http), json=body).status_code == 403
    assert http.post(ROOT + "/actions", headers=manager(http), json={**body, "assigneeId": "missing"}).status_code == 422
    assigned = http.post(ROOT + "/actions", headers=manager(http), json=body)
    assert assigned.status_code == 201, assigned.text
    action_id = assigned.json()["actionId"]
    with Session(engine) as db:
        db.add(AppUser(username="other-operator", role="operator", password_hash=hash_password("OtherOperatorPassword123!")))
        db.commit()
    other = login(http, "other-operator", "OtherOperatorPassword123!")
    other_headers = {"Authorization": f"Bearer {other.json()['accessToken']}"}
    assert http.patch(ROOT + "/actions/" + action_id, headers=other_headers, json={"status": "in_progress"}).status_code == 403
    started = http.patch(ROOT + "/actions/" + action_id, headers=operator(http), json={"status": "in_progress"})
    assert started.status_code == 200, started.text
    record = next(row for row in http.get(ROOT + "/actions", headers=manager(http)).json()["actions"] if row["actionId"] == action_id)
    assert record["assigneeUsername"] == "petugas"
    assert record["events"][-1]["actorUsername"] == "petugas"


def test_operator_manual_action_and_late_recheck(context):
    http, _ = context
    headers = operator(http)
    created = http.post(ROOT + "/actions", headers=headers, json={"decisionType": "manual_action", "actionType": "recheck", "notes": "Field observation"})
    assert created.status_code == 201, created.text
    action_id = created.json()["actionId"]
    assert created.json()["status"] == "assigned"
    performed = datetime.now(timezone.utc) - timedelta(minutes=2)
    done = http.patch(ROOT + "/actions/" + action_id, headers=headers, json={"status": "completed", "performedAt": performed.isoformat()})
    assert done.status_code == 200, done.text
    assert done.json()["evaluationStatus"] == "unavailable"
    reading = http.post(ROOT + "/readings", headers=headers, json={"sourceType": "manual", "sourceIdentifier": "FIELD-TEST", "recordedAt": datetime.now(timezone.utc).isoformat(), "measurements": [{"parameterCode": "DO", "value": 5.1, "unit": "mg/L"}]})
    assert reading.status_code == 201, reading.text
    attached = http.patch(ROOT + "/actions/" + action_id, headers=headers, json={"recheckReadingId": reading.json()["readingId"]})
    assert attached.status_code == 200, attached.text
    assert attached.json()["recheckReadingId"] == reading.json()["readingId"]
    assert attached.json()["evaluationStatus"] == "unavailable"
    assert http.patch(ROOT + "/actions/" + action_id, headers=headers, json={"status": "in_progress"}).status_code == 409


def test_queued_command_is_not_a_completed_treatment(context):
    http, _ = context
    headers = operator(http)
    result = http.post(ROOT + "/aerators/AER-001/commands", headers=headers, json={"targetState": "on", "reason": "Check aeration", "logDecision": True})
    assert result.status_code == 202, result.text
    status = http.get(ROOT + "/aerators/AER-001/status", headers=headers).json()
    action_id = status["latestCommand"]["relatedActionId"]
    assert http.patch(ROOT + "/actions/" + action_id, headers=headers, json={"status": "completed", "performedAt": datetime.now(timezone.utc).isoformat()}).status_code == 409
    assert http.patch(ROOT + "/actions/" + action_id, headers=headers, json={"status": "cancelled"}).status_code == 409
