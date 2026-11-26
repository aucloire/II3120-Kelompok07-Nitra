from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from app.models import (
    ActionEvent,
    AeratorCommand,
    AeratorCommandEvent,
    Alert,
    AppUser,
    Pond,
    TreatmentAction,
)
from app.models.notifications import NotificationRead
from app.services.demo_predictive_alerts import inactive_demo_alert_ids

FEED_LIMIT = 100
COMMAND_STATUSES = ("queued", "dispatched", "executed", "failed", "expired")


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _account_cutoff(user: AppUser):
    # Compare database timestamps directly (including SQLite's server defaults).
    return select(AppUser.created_at).where(AppUser.id == user.id).correlate(None).scalar_subquery()


def _alert_items(db: Session, user: AppUser, ids: set[str] | None = None) -> list[dict]:
    # Synthetic warnings may be logically resolved before the publisher updates them.
    # Apply visibility before LIMIT and use the same policy for read receipts.
    inactive = inactive_demo_alert_ids(db)
    active = Alert.status == "active"
    if inactive:
        active = and_(active, Alert.id.not_in(inactive))
    query = (select(Alert, Pond.name).join(Pond, Pond.id == Alert.pond_id)
             .where(or_(Alert.triggered_at >= _account_cutoff(user), active)))
    if ids is not None:
        query = query.where(Alert.id.in_(ids))
    else:
        query = query.order_by(Alert.triggered_at.desc(), Alert.id.desc()).limit(FEED_LIMIT)
    rows = db.execute(query).all()
    return [{
        "notificationId": f"alert:{alert.id}", "kind": "alert", "pondId": alert.pond_id,
        "pondName": pond_name, "createdAt": _utc(alert.triggered_at),
        "alertType": alert.alert_type, "parameterCode": alert.parameter_code,
        "alertStatus": "resolved" if alert.id in inactive else alert.status,
        "targetAt": _utc(alert.target_at),
    } for alert, pond_name in rows]


def _command_items(db: Session, user: AppUser, ids: set[int] | None = None) -> list[dict]:
    queued_ids = select(
        AeratorCommandEvent.command_id, func.min(AeratorCommandEvent.id).label("event_id")
    ).where(AeratorCommandEvent.status == "queued").group_by(AeratorCommandEvent.command_id).subquery()
    requester = aliased(AeratorCommandEvent)
    query = (select(AeratorCommandEvent, AeratorCommand, Pond.name, requester, AppUser.username)
        .select_from(AeratorCommandEvent)
        .join(AeratorCommand, AeratorCommand.id == AeratorCommandEvent.command_id)
        .join(Pond, Pond.id == AeratorCommand.pond_id)
        .outerjoin(queued_ids, queued_ids.c.command_id == AeratorCommand.id)
        .outerjoin(requester, requester.id == queued_ids.c.event_id)
        .outerjoin(AppUser, AppUser.id == requester.actor_user_id)
        .where(AeratorCommandEvent.status.in_(COMMAND_STATUSES),
               AeratorCommandEvent.created_at >= _account_cutoff(user)))
    if user.role != "manager":
        query = query.where(requester.actor_user_id == user.id)
    if ids is not None:
        query = query.where(AeratorCommandEvent.id.in_(ids))
    else:
        query = query.order_by(AeratorCommandEvent.created_at.desc(), AeratorCommandEvent.id.desc()).limit(FEED_LIMIT)
    return [{
        "notificationId": f"command:{event.id}", "kind": "command", "pondId": command.pond_id,
        "pondName": pond_name, "createdAt": _utc(event.created_at), "aeratorId": command.aerator_id,
        "commandId": command.id, "targetState": command.target_state, "commandStatus": event.status,
        "reason": command.reason, "requestedBy": username or (requester.actor_user_id if requester else None),
        "requesterRole": requester.actor_role if requester else None,
    } for event, command, pond_name, requester, username in db.execute(query)]


def _treatment_items(db: Session, user: AppUser, ids: set[int] | None = None) -> list[dict]:
    assignee = aliased(AppUser)
    query = (select(ActionEvent, TreatmentAction, Pond.name, AppUser.username, assignee.username)
        .join(TreatmentAction, TreatmentAction.id == ActionEvent.action_id)
        .join(Pond, Pond.id == TreatmentAction.pond_id)
        .outerjoin(AppUser, AppUser.id == ActionEvent.actor_user_id)
        .outerjoin(assignee, assignee.id == TreatmentAction.assignee_id)
        .where(ActionEvent.created_at >= _account_cutoff(user)))
    if user.role == "manager":
        first_completion = (select(func.min(ActionEvent.id).label("event_id"))
            .where(ActionEvent.status == "completed", ActionEvent.event_type == "updated")
            .group_by(ActionEvent.action_id).subquery())
        query = query.join(first_completion, first_completion.c.event_id == ActionEvent.id)
    else:
        query = query.where(
            TreatmentAction.assignee_id == user.id,
            TreatmentAction.decision_type == "field_check",
            ActionEvent.event_type == "created", ActionEvent.status == "assigned",
        )
    if ids is not None:
        query = query.where(ActionEvent.id.in_(ids))
    else:
        query = query.order_by(ActionEvent.created_at.desc(), ActionEvent.id.desc()).limit(FEED_LIMIT)
    return [{
        "notificationId": f"treatment:{event.id}", "kind": "treatment", "pondId": action.pond_id,
        "pondName": pond_name, "createdAt": _utc(event.created_at), "actionId": action.id,
        "actionType": action.action_type, "treatmentEvent": event.status,
        "treatmentStatus": action.status, "actorUsername": username,
        "assigneeUsername": assigned_username, "reason": event.notes,
    } for event, action, pond_name, username, assigned_username in db.execute(query)]


def get_notifications(db: Session, user: AppUser, kind: str = "all") -> dict:
    items = []
    if kind in ("all", "alert"):
        items.extend(_alert_items(db, user))
    if kind in ("all", "command"):
        items.extend(_command_items(db, user))
    if kind in ("all", "treatment"):
        items.extend(_treatment_items(db, user))
    items = sorted(items, key=lambda item: (item["createdAt"], item["kind"], int(item["notificationId"].split(":")[1]) if item["kind"] != "alert" else item["notificationId"]), reverse=True)[:FEED_LIMIT]
    read_ids = set(db.scalars(select(NotificationRead.notification_id).where(
        NotificationRead.user_id == user.id,
        NotificationRead.notification_id.in_([item["notificationId"] for item in items]),
    ))) if items else set()
    for item in items:
        item["read"] = item["notificationId"] in read_ids
    return {"notifications": items, "unreadCount": sum(not item["read"] for item in items), "limit": FEED_LIMIT}


def mark_notifications_read(db: Session, user: AppUser, notification_ids: list[str]) -> None:
    requested = set(notification_ids)
    alerts, commands, treatments = set(), set(), set()
    for key in requested:
        kind, _, value = key.partition(":")
        if kind == "alert" and 0 < len(value) <= 36:
            alerts.add(value)
        elif kind in ("command", "treatment") and value.isascii() and value.isdigit() and len(value) <= 10 and 0 < int(value) <= 2147483647:
            (commands if kind == "command" else treatments).add(int(value))
        else:
            raise HTTPException(status_code=422, detail="Invalid notification ID")
    available = {item["notificationId"] for item in (
        (_alert_items(db, user, alerts) if alerts else []) + (_command_items(db, user, commands) if commands else []) + (_treatment_items(db, user, treatments) if treatments else [])
    )}
    if requested != available:
        raise HTTPException(status_code=404, detail="Notification not found")
    existing = set(db.scalars(select(NotificationRead.notification_id).where(
        NotificationRead.user_id == user.id, NotificationRead.notification_id.in_(requested),
    )))
    for key in sorted(requested - existing):
        try:
            with db.begin_nested():
                db.add(NotificationRead(user_id=user.id, notification_id=key))
                db.flush()
        except IntegrityError:
            if db.get(NotificationRead, (user.id, key)) is None:
                raise
    db.commit()
