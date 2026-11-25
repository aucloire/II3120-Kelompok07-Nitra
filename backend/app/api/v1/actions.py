from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Request
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.core.ingest_auth import authorize_monitoring_read, authorize_threshold_write
from app.core.security import Principal, bearer_principal
from app.schemas.actions import (
    ActionChanged,
    ActionCreate,
    ActionCreated,
    ActionHistory,
    ActionStatus,
    ActionUpdate,
)
from app.services.actions import create_action, get_action_history, update_action

router = APIRouter(tags=["Treatment Evaluation"])


def authorize_action_create(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
    x_manager_key: Annotated[str | None, Header(alias="X-Manager-Key")] = None,
) -> Principal:
    if authorization is None:
        return authorize_threshold_write(request, db, x_manager_key, None)
    actor = bearer_principal(authorization, db)
    request.state.actor_label = actor.actor_label
    request.state.actor_role = actor.role
    return actor


@router.post(
    "/ponds/{pondId}/actions",
    status_code=201,
    response_model=ActionCreated,
)
def record_action(
    pondId: Annotated[str, Path(min_length=1, max_length=32)],
    payload: ActionCreate,
    db: Annotated[Session, Depends(get_db)],
    actor: Annotated[Principal, Depends(authorize_action_create)],
) -> dict:
    action = create_action(db, pondId, payload, actor.actor_label if actor.actor_user_id is None else actor.role, actor.actor_user_id)
    return {
        "actionId": action.id,
        "decisionType": action.decision_type,
        "actionType": action.action_type,
        "assigneeId": action.assignee_id,
        "status": action.status,
        "createdAt": action.created_at,
    }


@router.patch(
    "/ponds/{pondId}/actions/{actionId}",
    response_model=ActionChanged,
)
def record_action_progress(
    pondId: Annotated[str, Path(min_length=1, max_length=32)],
    actionId: Annotated[str, Path(min_length=1, max_length=36)],
    payload: ActionUpdate,
    db: Annotated[Session, Depends(get_db)],
    actor: Annotated[Principal, Depends(authorize_monitoring_read)],
) -> dict:
    action = update_action(db, pondId, actionId, payload, actor.actor_label if actor.actor_user_id is None else actor.role, actor.actor_user_id)
    return {
        "actionId": action.id,
        "status": action.status,
        "performedAt": action.performed_at,
        "recheckReadingId": action.recheck_reading_id,
        "evaluationStatus": action.evaluation_status,
        "updatedAt": action.updated_at,
    }


@router.get(
    "/ponds/{pondId}/actions",
    response_model=ActionHistory,
)
def list_actions(
    pondId: Annotated[str, Path(min_length=1, max_length=32)],
    db: Annotated[Session, Depends(get_db)],
    actor: Annotated[Principal, Depends(authorize_monitoring_read)],
    status: Annotated[ActionStatus | None, Query()] = None,
    from_at: Annotated[datetime | None, Query(alias="from")] = None,
    to_at: Annotated[datetime | None, Query(alias="to")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    mine: bool = False,
    actionId: Annotated[str | None, Query(min_length=1, max_length=36)] = None,
) -> dict:
    for timestamp in (from_at, to_at):
        if timestamp is not None and (timestamp.tzinfo is None or timestamp.utcoffset() is None):
            raise HTTPException(status_code=422, detail="from and to must include timezone offsets")
    if from_at is not None and to_at is not None and from_at > to_at:
        raise HTTPException(status_code=422, detail="from must be before or equal to to")
    if mine and actor.actor_user_id is None:
        raise HTTPException(status_code=401, detail="User account required for My assignments")
    return get_action_history(db, pondId, status, from_at, to_at, limit,
                              actor.actor_user_id if mine else None, actionId)
