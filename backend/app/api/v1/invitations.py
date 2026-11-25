"""Bearer-only manager invitations; registration always creates an operator."""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.core.ingest_auth import require_bearer_user
from app.core.security import hash_password
from app.models.invitations import RegistrationInvitation
from app.models.users import AppUser
from app.schemas.auth import UserIdentity

router = APIRouter()
DB = Annotated[Session, Depends(get_db)]


class RegistrationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(pattern=r"^[a-z0-9][a-z0-9_.-]{2,79}$")
    password: str = Field(min_length=12, max_length=1024)
    invitationCode: str = Field(min_length=43, max_length=43, pattern=r"^[A-Za-z0-9_-]+$")


def require_manager(request: Request, user: Annotated[AppUser, Depends(require_bearer_user)]) -> AppUser:
    if user.role != "manager":
        raise HTTPException(403, "Manager role required")
    request.state.actor_label = user.username
    request.state.actor_role = user.role
    return user


Manager = Annotated[AppUser, Depends(require_manager)]


def digest(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def view(invite: RegistrationInvitation) -> dict:
    status = "used" if invite.used_at else "revoked" if invite.revoked_at else "expired" if utc(invite.expires_at) <= datetime.now(timezone.utc) else "active"
    return {"invitationId": invite.id, "createdAt": utc(invite.created_at), "expiresAt": utc(invite.expires_at), "status": status}


@router.post("/invitations", status_code=201)
def create_invitation(db: DB, manager: Manager) -> dict:
    code = secrets.token_urlsafe(32)
    invite = RegistrationInvitation(code_hash=digest(code), created_by=manager.id,
                                    expires_at=datetime.now(timezone.utc) + timedelta(hours=24))
    db.add(invite)
    db.commit()
    db.refresh(invite)
    return {**view(invite), "invitationCode": code}


@router.get("/invitations")
def list_invitations(db: DB, manager: Manager) -> dict:
    items = db.scalars(select(RegistrationInvitation).order_by(RegistrationInvitation.created_at.desc()).limit(100))
    return {"invitations": [view(item) for item in items]}


@router.post("/invitations/{invitation_id}/revoke")
def revoke_invitation(invitation_id: str, db: DB, manager: Manager) -> dict:
    now = datetime.now(timezone.utc)
    result = db.execute(update(RegistrationInvitation).where(
        RegistrationInvitation.id == invitation_id,
        RegistrationInvitation.used_at.is_(None), RegistrationInvitation.revoked_at.is_(None),
        RegistrationInvitation.expires_at > now,
    ).values(revoked_at=now))
    if result.rowcount != 1:
        db.rollback()
        raise HTTPException(409, "Invitation is not active")
    db.commit()
    return {"status": "revoked"}


@router.post("/register", response_model=UserIdentity, status_code=201)
def register(payload: RegistrationRequest, db: DB) -> dict:
    now = datetime.now(timezone.utc)
    # Claim first with a conditional UPDATE. The claim and account insertion share
    # one transaction, so concurrent requests cannot consume the same code twice.
    result = db.execute(update(RegistrationInvitation).where(
        RegistrationInvitation.code_hash == digest(payload.invitationCode),
        RegistrationInvitation.used_at.is_(None), RegistrationInvitation.revoked_at.is_(None),
        RegistrationInvitation.expires_at > now,
    ).values(used_at=now))
    if result.rowcount != 1:
        db.rollback()
        raise HTTPException(400, "Invalid, expired or already used invitation")
    user = AppUser(username=payload.username, password_hash=hash_password(payload.password), role="operator")
    db.add(user)
    try:
        db.flush()
        identity = {"userId": user.id, "username": user.username, "role": user.role}
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Username is already in use") from exc
    return identity
