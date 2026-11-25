from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.invitations import RegistrationInvitation
from test_auth_security import context, manager, operator, login, ROOT

PASSWORD = "NewOperatorPassword123!"


def create(http, headers):
    result = http.post(ROOT + "/auth/invitations", headers=headers)
    assert result.status_code == 201, result.text
    return result.json()


def register(http, code, username="newoperator", **extra):
    return http.post(ROOT + "/auth/register", json={
        "username": username, "password": PASSWORD, "invitationCode": code, **extra,
    })


def test_invitation_registration_and_permissions(context):
    http, engine = context
    assert http.post(ROOT + "/auth/invitations").status_code == 401
    assert http.post(ROOT + "/auth/invitations", headers=operator(http)).status_code == 403
    headers = manager(http)
    invitation = create(http, headers)
    code = invitation["invitationCode"]
    assert code not in http.get(ROOT + "/auth/invitations", headers=headers).text
    with Session(engine) as db:
        stored = db.scalar(select(RegistrationInvitation))
        assert stored.code_hash != code
    assert register(http, code, role="manager").status_code == 422
    assert register(http, code).json()["role"] == "operator"
    assert register(http, code, "secondoperator").status_code == 400
    token = login(http, "newoperator", PASSWORD)
    assert token.status_code == 200
    assert token.json()["role"] == "operator"


def test_expired_revoked_and_duplicate_username(context):
    http, engine = context
    headers = manager(http)
    expired = create(http, headers)
    with Session(engine) as db:
        db.get(RegistrationInvitation, expired["invitationId"]).expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
        db.commit()
    assert register(http, expired["invitationCode"]).status_code == 400
    revoked = create(http, headers)
    assert http.post(ROOT + f"/auth/invitations/{revoked['invitationId']}/revoke", headers=headers).status_code == 200
    assert register(http, revoked["invitationCode"]).status_code == 400
    valid = create(http, headers)["invitationCode"]
    assert register(http, valid, "admin").status_code == 409
    assert register(http, valid).status_code == 201
