import os
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    ActionEvent,
    Aerator,
    AeratorCommand,
    AeratorCommandEvent,
    Pond,
    TreatmentAction,
)
from app.schemas.aerators import AeratorCommandCreate
from app.services.monitoring import _utc

PENDING_STATUSES = ("queued", "dispatched")


def _require_aerator(db: Session, pond_id: str, aerator_id: str) -> Aerator:
    if db.get(Pond, pond_id) is None:
        raise HTTPException(status_code=404, detail="Pond not found")
    aerator = db.scalar(
        select(Aerator)
        .where(Aerator.id == aerator_id, Aerator.pond_id == pond_id)
        .with_for_update()
    )
    if aerator is None:
        raise HTTPException(status_code=404, detail="Aerator not found")
    return aerator


def _command_ttl() -> timedelta:
    try:
        ttl = int(os.getenv("NITRA_AERATOR_COMMAND_TTL_SECONDS", "300"))
    except ValueError as exc:
        raise HTTPException(status_code=503, detail="Invalid aerator command TTL") from exc
    if ttl < 10 or ttl > 3600:
        raise HTTPException(status_code=503, detail="Invalid aerator command TTL")
    return timedelta(seconds=ttl)


def _expire_commands(db: Session, aerator_id: str, now: datetime) -> bool:
    commands = list(
        db.scalars(
            select(AeratorCommand).where(
                AeratorCommand.aerator_id == aerator_id,
                AeratorCommand.command_status.in_(PENDING_STATUSES),
            )
        )
    )
    changed = False
    for command in commands:
        if _utc(command.expires_at) <= now:
            command.command_status = "expired"
            command.updated_at = now
            db.add(
                AeratorCommandEvent(
                    command_id=command.id, status="expired", actor_role="system"
                )
            )
            changed = True
    if changed:
        db.flush()
    return changed


def queue_aerator_command(
    db: Session,
    pond_id: str,
    aerator_id: str,
    payload: AeratorCommandCreate,
    idempotency_key: str | None,
    actor_role: str = "manager_key",
    actor_user_id: str | None = None,
) -> AeratorCommand:
    aerator = _require_aerator(db, pond_id, aerator_id)
    if not db.get(Pond, pond_id).is_active:
        raise HTTPException(status_code=409, detail="Pond is inactive")
    if not aerator.is_active:
        raise HTTPException(status_code=409, detail="Aerator is inactive")

    now = datetime.now(timezone.utc)
    _expire_commands(db, aerator_id, now)

    if idempotency_key is not None:
        existing = db.scalar(
            select(AeratorCommand).where(
                AeratorCommand.aerator_id == aerator_id,
                AeratorCommand.idempotency_key == idempotency_key,
            )
        )
        if existing is not None:
            if (
                existing.target_state != payload.target_state
                or existing.reason != payload.reason
                or existing.related_action_id != payload.related_action_id
            ):
                raise HTTPException(status_code=409, detail="Idempotency key already used")
            db.commit()
            db.refresh(existing)
            return existing

    related_action = None
    if payload.related_action_id is not None:
        related_action = db.get(TreatmentAction, payload.related_action_id)
        if related_action is None or related_action.pond_id != pond_id:
            raise HTTPException(status_code=422, detail="relatedActionId must belong to pond")
        if related_action.status in {"completed", "cancelled"}:
            raise HTTPException(status_code=409, detail="Related action is already closed")

    pending = db.scalar(
        select(AeratorCommand.id).where(
            AeratorCommand.aerator_id == aerator_id,
            AeratorCommand.command_status.in_(PENDING_STATUSES),
        )
    )
    if pending is not None:
        raise HTTPException(status_code=409, detail="Aerator already has an active command")

    command = AeratorCommand(
        pond_id=pond_id,
        aerator_id=aerator_id,
        target_state=payload.target_state,
        reason=payload.reason,
        related_action_id=payload.related_action_id,
        idempotency_key=idempotency_key,
        command_status="queued",
        confirmation_level="unavailable",
        created_at=now,
        updated_at=now,
        expires_at=now + _command_ttl(),
    )
    try:
        db.add(command)
        db.flush()
        db.add(
            AeratorCommandEvent(
                command_id=command.id, status="queued", actor_role=actor_role,
                actor_user_id=actor_user_id
            )
        )
        if related_action is not None:
            related_action.aerator_id = aerator_id
            related_action.aerator_command_id = command.id
            db.add(
                ActionEvent(
                    action_id=related_action.id,
                    event_type="updated",
                    status=related_action.status,
                    actor_role=actor_role,
                    actor_user_id=actor_user_id,
                    notes=f"Aerator command {command.id} queued; execution unverified",
                )
            )
        db.commit()
        db.refresh(command)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Aerator command conflict") from exc
    return command


def get_aerator_status(db: Session, pond_id: str, aerator_id: str) -> dict:
    aerator = _require_aerator(db, pond_id, aerator_id)
    return {
        "aeratorId": aerator.id,
        "connectionStatus": aerator.connection_status,
        "reportedState": aerator.reported_state,
        "lastReportedAt": _utc(aerator.last_reported_at)
        if aerator.last_reported_at is not None else None,
        "confirmationLevel": aerator.confirmation_level,
        "physicalStateVerified": aerator.physical_state_verified,
    }


def get_command_status(
    db: Session, pond_id: str, aerator_id: str, command_id: str
) -> dict:
    _require_aerator(db, pond_id, aerator_id)
    command = db.scalar(
        select(AeratorCommand).where(
            AeratorCommand.id == command_id,
            AeratorCommand.pond_id == pond_id,
            AeratorCommand.aerator_id == aerator_id,
        )
    )
    if command is None:
        raise HTTPException(status_code=404, detail="Command not found")
    if _expire_commands(db, aerator_id, datetime.now(timezone.utc)):
        db.commit()
        db.refresh(command)
    return {
        "commandId": command.id,
        "aeratorId": command.aerator_id,
        "targetState": command.target_state,
        "commandStatus": command.command_status,
        "confirmationLevel": command.confirmation_level,
        "relatedActionId": command.related_action_id,
        "createdAt": _utc(command.created_at),
        "updatedAt": _utc(command.updated_at),
        "expiresAt": _utc(command.expires_at),
    }
