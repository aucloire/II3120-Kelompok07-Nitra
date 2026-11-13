from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ActionEvent, Alert, Measurement, Pond, Reading, TreatmentAction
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
    if payload.alert_id is not None:
        alert = db.get(Alert, payload.alert_id)
        if alert is None or alert.pond_id != pond_id:
            raise HTTPException(status_code=422, detail="alertId must refer to an alert in this pond")

    action = TreatmentAction(
        pond_id=pond_id,
        decision_type=payload.decision_type,
        action_type=payload.action_type,
        assignee_id=payload.assignee_id,
        alert_id=payload.alert_id,
        notes=payload.notes,
        status="assigned" if payload.assignee_id else "pending",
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
    _require_pond(db, pond_id)
    action = db.scalar(
        select(TreatmentAction)
        .where(TreatmentAction.id == action_id, TreatmentAction.pond_id == pond_id)
        .with_for_update()
    )
    if action is None:
        raise HTTPException(status_code=404, detail="Action not found")
    if action.status in {"completed", "cancelled"}:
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
        if when < _utc(action.created_at) - timedelta(seconds=5):
            raise HTTPException(status_code=422, detail="performedAt precedes action creation")
        if when > now + timedelta(minutes=5):
            raise HTTPException(status_code=422, detail="performedAt cannot be far in the future")
    if new_status == "completed" and performed_at is None:
        raise HTTPException(status_code=422, detail="completed action requires performedAt")

    if payload.recheck_reading_id is not None:
        recheck = db.get(Reading, payload.recheck_reading_id)
        if recheck is None or recheck.pond_id != pond_id:
            raise HTTPException(status_code=422, detail="recheckReadingId must belong to this pond")
        if _utc(recheck.recorded_at) < _utc(action.created_at) - timedelta(seconds=5):
            raise HTTPException(status_code=422, detail="recheck reading predates action")
        if action.alert_id is not None:
            alert = db.get(Alert, action.alert_id)
            if alert is not None and alert.reading_id is not None:
                baseline = db.get(Reading, alert.reading_id)
                if baseline is not None and _utc(recheck.recorded_at) <= _utc(baseline.recorded_at):
                    raise HTTPException(status_code=422, detail="recheck must follow alert reading")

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


def _serialize_action(action: TreatmentAction, events: list[ActionEvent]) -> dict:
    return {
        "actionId": action.id,
        "decisionType": action.decision_type,
        "actionType": action.action_type,
        "assigneeId": action.assignee_id,
        "alertId": action.alert_id,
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
                "notes": event.notes,
                "createdAt": _utc(event.created_at),
            }
            for event in events
        ],
    }


def get_action_history(
    db: Session, pond_id: str, status: str | None,
    start: datetime | None, end: datetime | None, limit: int
) -> dict:
    _require_pond(db, pond_id)
    query = select(TreatmentAction).where(TreatmentAction.pond_id == pond_id)
    if status:
        query = query.where(TreatmentAction.status == status)
    if start:
        query = query.where(TreatmentAction.created_at >= _utc(start))
    if end:
        query = query.where(TreatmentAction.created_at <= _utc(end))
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
    return {
        "pondId": pond_id,
        "actions": [_serialize_action(action, events_by_id[action.id]) for action in actions],
    }
