from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import AppUser
from test_auth_security import context, login, manager, operator

ROOT = "/api/v1/ponds/P001/actions"
NOTIFICATIONS = "/api/v1/notifications"


def test_assignment_notifications_and_direct_completion(context):
    http, engine = context
    mg, op = manager(http), operator(http)
    identity = http.get("/api/v1/auth/me", headers=op).json()
    with Session(engine) as db:
        db.add(AppUser(username="other-field", role="operator", password_hash=hash_password("OtherPassword123!")))
        db.commit()
    other = login(http, "other-field", "OtherPassword123!").json()["accessToken"]
    other_headers = {"Authorization": f"Bearer {other}"}
    action = http.post(ROOT, headers=mg, json={"decisionType": "field_check", "actionType": "recheck", "assigneeId": identity["userId"], "notes": "Verify DO"})
    assert action.status_code == 201, action.text
    action_id = action.json()["actionId"]
    items = http.get(NOTIFICATIONS + "?kind=treatment", headers=op).json()["notifications"]
    assert len(items) == 1
    item = items[0]
    assert item["actionId"] == action_id and item["treatmentEvent"] == "assigned"
    assert item["reason"] == "Verify DO" and not item["read"]
    assert http.get(NOTIFICATIONS + "?kind=treatment", headers=other_headers).json()["notifications"] == []
    receipt = {"notificationIds": [item["notificationId"]]}
    assert http.post(NOTIFICATIONS + "/read", headers=other_headers, json=receipt).status_code == 404
    assert http.post(NOTIFICATIONS + "/read", headers=op, json=receipt).status_code == 204
    assert http.get(NOTIFICATIONS + "?kind=treatment", headers=op).json()["unreadCount"] == 0
    assert http.get(ROOT + "?mine=true", headers=op).json()["actions"][0]["actionId"] == action_id
    assert http.get(ROOT + "?mine=true", headers=other_headers).json()["actions"] == []
    assert http.get(ROOT + "?actionId=" + action_id, headers=op).json()["actions"][0]["actionId"] == action_id
    assert http.get(NOTIFICATIONS + "?kind=treatment", headers=mg).json()["notifications"] == []
    done = http.patch(ROOT + "/" + action_id, headers=op, json={"status": "completed", "performedAt": datetime.now(timezone.utc).isoformat(), "notes": "Rechecked"})
    assert done.status_code == 200, done.text
    completed = http.get(NOTIFICATIONS + "?kind=treatment", headers=mg).json()["notifications"]
    assert len(completed) == 1 and completed[0]["treatmentEvent"] == "completed"
    assert completed[0]["actorUsername"] == identity["username"]
    assert completed[0]["actionId"] == action_id
    row = http.get(ROOT + "?actionId=" + action_id, headers=op).json()["actions"][0]
    assert [event["status"] for event in row["events"]] == ["assigned", "completed"]
