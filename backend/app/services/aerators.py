import os
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    ActionEvent,
    Alert,
    AppUser,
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
    if payload.log_decision and payload.related_action_id is not None:
        raise HTTPException(status_code=422, detail="Use either logDecision or relatedActionId")
    if payload.alert_id is not None and not payload.log_decision:
        raise HTTPException(status_code=422, detail="alertId requires logDecision")

    if idempotency_key is not None:
        existing = db.scalar(
            select(AeratorCommand).where(
                AeratorCommand.aerator_id == aerator_id,
                AeratorCommand.idempotency_key == idempotency_key,
            )
        )
        if existing is not None:
            original = db.scalar(select(AeratorCommandEvent).where(
                AeratorCommandEvent.command_id == existing.id,
                AeratorCommandEvent.status == "queued",
            ).order_by(AeratorCommandEvent.id).limit(1))
            action = db.get(TreatmentAction, existing.related_action_id) if existing.related_action_id else None
            same_link = (
                action is not None and action.decision_type == "confirm_aerator_command"
                and action.alert_id == payload.alert_id
            ) if payload.log_decision else existing.related_action_id == payload.related_action_id
            if (
                existing.target_state != payload.target_state
                or existing.reason != payload.reason
                or not same_link
                or original is None
                or original.actor_user_id != actor_user_id
                or (actor_user_id is None and original.actor_role != actor_role)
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

    if payload.alert_id is not None:
        alert = db.get(Alert, payload.alert_id)
        if alert is None or alert.pond_id != pond_id:
            raise HTTPException(status_code=422, detail="alertId must belong to pond")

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
        if payload.log_decision:
            related_action = TreatmentAction(
                pond_id=pond_id, decision_type="confirm_aerator_command",
                action_type="aeration" if payload.target_state == "on" else "aeration_shutdown",
                alert_id=payload.alert_id, notes=payload.reason, status="pending",
            )
            db.add(related_action)
            db.flush()
            command.related_action_id = related_action.id
            db.add(ActionEvent(
                action_id=related_action.id, event_type="created", status="pending",
                actor_role=actor_role, actor_user_id=actor_user_id, notes=payload.reason,
            ))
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


def _command_record(command: AeratorCommand, event: AeratorCommandEvent | None, username: str | None) -> dict:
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
        "reason": command.reason,
        "actor": {"userId": event.actor_user_id, "username": username, "role": event.actor_role} if event else None,
    }


def _command_records(db: Session, commands: list[AeratorCommand]) -> list[dict]:
    if not commands:
        return []
    events = db.execute(select(AeratorCommandEvent, AppUser.username)
        .outerjoin(AppUser, AppUser.id == AeratorCommandEvent.actor_user_id)
        .where(AeratorCommandEvent.command_id.in_([command.id for command in commands]),
               AeratorCommandEvent.status == "queued")
        .order_by(AeratorCommandEvent.id)).all()
    actors = {}
    for event, username in events:
        actors.setdefault(event.command_id, (event, username))
    return [_command_record(command, *actors.get(command.id, (None, None))) for command in commands]


def get_aerator_status(db: Session, pond_id: str, aerator_id: str) -> dict:
    aerator = _require_aerator(db, pond_id, aerator_id)
    if _expire_commands(db, aerator_id, datetime.now(timezone.utc)):
        db.commit()
    commands = list(db.scalars(select(AeratorCommand).where(
        AeratorCommand.pond_id == pond_id, AeratorCommand.aerator_id == aerator_id,
    ).order_by(AeratorCommand.created_at.desc(), AeratorCommand.id.desc()).limit(50)))
    history = _command_records(db, commands)
    return {
        "aeratorId": aerator.id,
        "connectionStatus": aerator.connection_status,
        "reportedState": aerator.reported_state,
        "lastReportedAt": _utc(aerator.last_reported_at)
        if aerator.last_reported_at is not None else None,
        "confirmationLevel": aerator.confirmation_level,
        "physicalStateVerified": aerator.physical_state_verified,
        "isActive": aerator.is_active,
        "latestCommand": history[0] if history else None,
        "recentCommands": history,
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
    return _command_records(db, [command])[0]
