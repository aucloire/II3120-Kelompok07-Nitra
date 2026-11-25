from typing import Annotated

from fastapi import APIRouter, Depends, Header, Path, Request
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.core.ingest_auth import authorize_monitoring_read, authorize_threshold_write
from app.core.security import Principal, bearer_principal
from app.schemas.aerators import AeratorCommandCreate, AeratorStatus, CommandAccepted, CommandStatus
from app.services.aerators import get_aerator_status, get_command_status, queue_aerator_command

router = APIRouter(tags=["Aerator Control"])


def authorize_aerator_command(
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
    "/ponds/{pondId}/aerators/{aeratorId}/commands",
    status_code=202,
    response_model=CommandAccepted,
)
def send_aerator_command(
    pondId: Annotated[str, Path(min_length=1, max_length=32)],
    aeratorId: Annotated[str, Path(min_length=1, max_length=32)],
    payload: AeratorCommandCreate,
    db: Annotated[Session, Depends(get_db)],
    actor: Annotated[Principal, Depends(authorize_aerator_command)],
    idempotency_key: Annotated[
        str | None, Header(alias="Idempotency-Key", min_length=8, max_length=128)
    ] = None,
) -> dict:
    command = queue_aerator_command(
        db, pondId, aeratorId, payload, idempotency_key,
        actor.actor_label if actor.actor_user_id is None else actor.role, actor.actor_user_id,
    )
    return {
        "commandId": command.id,
        "aeratorId": command.aerator_id,
        "targetState": command.target_state,
        "commandStatus": command.command_status,
        "createdAt": command.created_at,
    }


@router.get(
    "/ponds/{pondId}/aerators/{aeratorId}/status",
    response_model=AeratorStatus,
    dependencies=[Depends(authorize_monitoring_read)],
)
def read_aerator_status(
    pondId: Annotated[str, Path(min_length=1, max_length=32)],
    aeratorId: Annotated[str, Path(min_length=1, max_length=32)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    return get_aerator_status(db, pondId, aeratorId)


@router.get(
    "/ponds/{pondId}/aerators/{aeratorId}/commands/{commandId}",
    response_model=CommandStatus,
    dependencies=[Depends(authorize_monitoring_read)],
)
def read_command_status(
    pondId: Annotated[str, Path(min_length=1, max_length=32)],
    aeratorId: Annotated[str, Path(min_length=1, max_length=32)],
    commandId: Annotated[str, Path(min_length=1, max_length=36)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    return get_command_status(db, pondId, aeratorId, commandId)
