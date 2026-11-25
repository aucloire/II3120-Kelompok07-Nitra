from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import case, select
from sqlalchemy.orm import Session

from app.models import (
    ActionEvent,
    AeratorCommand,
    Alert,
    AppUser,
    Measurement,
    Pond,
    Reading,
    TreatmentAction,
)
from app.schemas.actions import ActionCreate, ActionUpdate
from app.services.monitoring import _utc

TRANSITIONS: dict[str, set[str]] = {
    "pending": {"in_progress", "completed", "cancelled"},
    "assigned": {"in_progress", "completed", "cancelled"},
    "in_progress": {"completed", "cancelled"},
    "completed": set(),
    "cancelled": set(),
}


def _require_pond(db: Session, pond_id: str) -> Pond:
    pond = db.get(Pond, pond_id)
    if pond is None:
        raise HTTPException(status_code=404, detail="Pond not found")
    return pond


def _evaluation_distance(value: Decimal, alert: Alert) -> Decimal:
    low = alert.min_value_snapshot
    high = alert.max_value_snapshot
    if low is not None and value < low:
        return low - value
    if high is not None and value > high:
        return value - high
    return Decimal("0")


def _evaluate_action(db: Session, action: TreatmentAction) -> None:
    action.evaluation_status = "unavailable"
    action.evaluation_parameter_code = None
    action.evaluation_before_value = None
    action.evaluation_after_value = None
    if not action.alert_id or not action.recheck_reading_id:
        return
    alert = db.get(Alert, action.alert_id)
    if alert is None or alert.alert_type != "actual" or alert.observed_value is None:
        return
    recheck = db.get(Reading, action.recheck_reading_id)
    if recheck is None or recheck.pond_id != action.pond_id:
        return
    measurement = db.scalar(
        select(Measurement).where(
            Measurement.reading_id == recheck.id,
            Measurement.parameter_code == alert.parameter_code,
            Measurement.validation_status == "valid",
        )
    )
    if measurement is None:
        return
    before = _evaluation_distance(alert.observed_value, alert)
    after = _evaluation_distance(measurement.value, alert)
    action.evaluation_status = (
        "improved" if after < before else "worsened" if after > before else "unchanged"
    )
    action.evaluation_parameter_code = alert.parameter_code
    action.evaluation_before_value = alert.observed_value
    action.evaluation_after_value = measurement.value


def create_action(
    db: Session, pond_id: str, payload: ActionCreate,
    actor_role: str = "manager_key", actor_user_id: str | None = None,
) -> TreatmentAction:
    pond = _require_pond(db, pond_id)
    if not pond.is_active:
        raise HTTPException(status_code=409, detail="Pond is inactive")
    assignee_id = payload.assignee_id
    if actor_role == "operator":
        if payload.decision_type != "manual_action" or payload.action_type not in {"recheck", "aeration", "other"}:
            raise HTTPException(status_code=403, detail="Operators can record only manual actions")
        if assignee_id is not None and assignee_id != actor_user_id:
            raise HTTPException(status_code=403, detail="Operators cannot assign actions to other users")
        assignee_id = actor_user_id
    if actor_user_id is not None and assignee_id is not None:
        assignee = db.get(AppUser, assignee_id)
        if assignee is None or not assignee.is_active or assignee.role != "operator":
            raise HTTPException(status_code=422, detail="Select an active operator")
    if actor_user_id is not None and payload.decision_type == "field_check" and not assignee_id:
        raise HTTPException(status_code=422, detail="Field checks require an assigned operator")
    if payload.alert_id is not None:
        alert = db.get(Alert, payload.alert_id)
        if alert is None or alert.pond_id != pond_id:
            raise HTTPException(status_code=422, detail="alertId must refer to an alert in this pond")

    action = TreatmentAction(
        pond_id=pond_id,
        decision_type=payload.decision_type,
        action_type=payload.action_type,
        assignee_id=assignee_id,
        alert_id=payload.alert_id,
        notes=payload.notes,
        status="assigned" if assignee_id else "pending",
    )
    db.add(action)
    db.flush()
    db.add(
        ActionEvent(
            action_id=action.id,
            event_type="created",
            status=action.status,
            actor_role=actor_role,
            actor_user_id=actor_user_id,
            notes=payload.notes,
        )
    )
    db.commit()
    db.refresh(action)
    return action


def update_action(
    db: Session, pond_id: str, action_id: str, payload: ActionUpdate,
    actor_role: str = "operator_key", actor_user_id: str | None = None,
) -> TreatmentAction:
    pond = _require_pond(db, pond_id)
    if not pond.is_active:
        raise HTTPException(status_code=409, detail="Pond is inactive")
    action = db.scalar(
        select(TreatmentAction)
        .where(TreatmentAction.id == action_id, TreatmentAction.pond_id == pond_id)
        .with_for_update()
    )
    if action is None:
        raise HTTPException(status_code=404, detail="Action not found")
    if actor_role == "operator" and action.assignee_id not in (None, actor_user_id):
        raise HTTPException(status_code=403, detail="This action is assigned to another operator")
    if actor_user_id is not None and {"aerator_id", "aerator_command_id"} & payload.model_fields_set:
        raise HTTPException(status_code=403, detail="Aerator command links are managed by the command service")
    late_recheck = (
        action.status == "completed" and action.recheck_reading_id is None
        and payload.model_fields_set == {"recheck_reading_id"}
        and payload.recheck_reading_id is not None
    )
    if action.status in {"completed", "cancelled"} and not late_recheck:
        raise HTTPException(status_code=409, detail="Action is already in a terminal status")

    if payload.status is not None and payload.status != action.status:
        if payload.status not in TRANSITIONS[action.status]:
            raise HTTPException(status_code=409, detail="Invalid action status transition")

    now = datetime.now(timezone.utc)
    performed_at = (
        payload.performed_at
        if "performed_at" in payload.model_fields_set
        else action.performed_at
    )
    new_status = payload.status or action.status
    if payload.performed_at is not None:
        when = _utc(payload.performed_at)
        if action.decision_type != "manual_action" and when < _utc(action.created_at) - timedelta(seconds=60 if actor_user_id else 5):
            raise HTTPException(status_code=422, detail="performedAt precedes action creation")
        if when > now + timedelta(minutes=5):
            raise HTTPException(status_code=422, detail="performedAt cannot be far in the future")
    if new_status == "completed" and performed_at is None:
        raise HTTPException(status_code=422, detail="completed action requires performedAt")
    if actor_user_id is not None and new_status == "completed" and action.aerator_command_id:
        command = db.get(AeratorCommand, action.aerator_command_id)
        if command is None or command.command_status != "executed":
            raise HTTPException(status_code=409, detail="Aerator command execution is not confirmed")
    if actor_user_id is not None and new_status == "cancelled" and action.aerator_command_id:
        command = db.get(AeratorCommand, action.aerator_command_id)
        if command is not None and command.command_status in {"queued", "dispatched"}:
            raise HTTPException(status_code=409, detail="The aerator command is still active; cancellation would not stop the equipment")

    recheck_id = payload.recheck_reading_id if "recheck_reading_id" in payload.model_fields_set else action.recheck_reading_id
    if recheck_id is not None:
        recheck = db.get(Reading, recheck_id)
        if recheck is None or recheck.pond_id != pond_id:
            raise HTTPException(status_code=422, detail="recheckReadingId must belong to this pond")
        if action.decision_type != "manual_action" and _utc(recheck.recorded_at) < _utc(action.created_at) - timedelta(seconds=5):
            raise HTTPException(status_code=422, detail="recheck reading predates action")
        if actor_user_id is not None:
            if performed_at is None or _utc(recheck.recorded_at) < _utc(performed_at):
                raise HTTPException(status_code=422, detail="Recheck must be recorded at or after the treatment")
            if _utc(recheck.recorded_at) > now + timedelta(minutes=5):
                raise HTTPException(status_code=422, detail="Recheck time is in the future")
            measurement_query = select(Measurement.id).where(
                Measurement.reading_id == recheck.id, Measurement.validation_status == "valid"
            )
            if action.alert_id is not None:
                alert = db.get(Alert, action.alert_id)
                if alert is not None:
                    measurement_query = measurement_query.where(Measurement.parameter_code == alert.parameter_code)
            if db.scalar(measurement_query.limit(1)) is None:
                raise HTTPException(status_code=422, detail="Recheck requires a validated measurement for the relevant parameter")
        if action.alert_id is not None:
            alert = db.get(Alert, action.alert_id)
            if alert is not None and alert.reading_id is not None:
                baseline = db.get(Reading, alert.reading_id)
                if baseline is not None and _utc(recheck.recorded_at) <= _utc(baseline.recorded_at):
                    raise HTTPException(status_code=422, detail="recheck must follow alert reading")

    if actor_role == "operator" and action.assignee_id is None and not late_recheck:
        action.assignee_id = actor_user_id
    if payload.status is not None:
        action.status = payload.status
    for key in ("performed_at", "aerator_id", "aerator_command_id", "recheck_reading_id", "notes"):
        if key in payload.model_fields_set:
            setattr(action, key, getattr(payload, key))
    if action.status == "completed":
        _evaluate_action(db, action)
    elif action.status == "cancelled":
        action.evaluation_status = "unavailable"

    db.add(
        ActionEvent(
            action_id=action.id,
            event_type="updated",
            status=action.status,
            actor_role=actor_role,
            actor_user_id=actor_user_id,
            notes=payload.notes if "notes" in payload.model_fields_set else None,
        )
    )
    db.commit()
    db.refresh(action)
    return action


def _serialize_action(action: TreatmentAction, events: list[ActionEvent], users: dict, alerts: dict) -> dict:
    alert = alerts.get(action.alert_id)
    return {
        "actionId": action.id,
        "decisionType": action.decision_type,
        "actionType": action.action_type,
        "assigneeId": action.assignee_id,
        "assigneeUsername": users.get(action.assignee_id),
        "alertId": action.alert_id,
        "alertType": alert.alert_type if alert else None,
        "alertParameterCode": alert.parameter_code if alert else None,
        "status": action.status,
        "notes": action.notes,
        "aeratorId": action.aerator_id,
        "aeratorCommandId": action.aerator_command_id,
        "performedAt": _utc(action.performed_at) if action.performed_at else None,
        "recheckReadingId": action.recheck_reading_id,
        "evaluationStatus": action.evaluation_status,
        "evaluationParameterCode": action.evaluation_parameter_code,
        "evaluationBeforeValue": float(action.evaluation_before_value)
        if action.evaluation_before_value is not None else None,
        "evaluationAfterValue": float(action.evaluation_after_value)
        if action.evaluation_after_value is not None else None,
        "createdAt": _utc(action.created_at),
        "updatedAt": _utc(action.updated_at),
        "events": [
            {
                "eventType": event.event_type,
                "status": event.status,
                "actorRole": event.actor_role,
                "actorUserId": event.actor_user_id,
                "actorUsername": users.get(event.actor_user_id),
                "notes": event.notes,
                "createdAt": _utc(event.created_at),
            }
            for event in events
        ],
    }


def get_action_history(
    db: Session, pond_id: str, status: str | None,
    start: datetime | None, end: datetime | None, limit: int,
    assignee_id: str | None = None, action_id: str | None = None,
) -> dict:
    _require_pond(db, pond_id)
    query = select(TreatmentAction).where(TreatmentAction.pond_id == pond_id)
    if status:
        query = query.where(TreatmentAction.status == status)
    if start:
        query = query.where(TreatmentAction.created_at >= _utc(start))
    if end:
        query = query.where(TreatmentAction.created_at <= _utc(end))
    if assignee_id is not None:
        query = query.where(TreatmentAction.assignee_id == assignee_id).order_by(
            case((TreatmentAction.status.in_(("assigned", "pending", "in_progress")), 0), else_=1)
        )
    if action_id is not None:
        query = query.where(TreatmentAction.id == action_id)
    actions = list(db.scalars(query.order_by(TreatmentAction.created_at.desc(), TreatmentAction.id.desc()).limit(limit)))
    events_by_id: dict[str, list[ActionEvent]] = {a.id: [] for a in actions}
    if actions:
        events = db.scalars(
            select(ActionEvent)
            .where(ActionEvent.action_id.in_(events_by_id))
            .order_by(ActionEvent.created_at, ActionEvent.id)
        )
        for event in events:
            events_by_id[event.action_id].append(event)
    user_ids = {a.assignee_id for a in actions if a.assignee_id}
    user_ids.update(e.actor_user_id for events in events_by_id.values() for e in events if e.actor_user_id)
    users = dict(db.execute(select(AppUser.id, AppUser.username).where(AppUser.id.in_(user_ids))).all()) if user_ids else {}
    alert_ids = {a.alert_id for a in actions if a.alert_id}
    alerts = {a.id: a for a in db.scalars(select(Alert).where(Alert.id.in_(alert_ids)))} if alert_ids else {}
    return {
        "pondId": pond_id,
        "actions": [_serialize_action(action, events_by_id[action.id], users, alerts) for action in actions],
    }
