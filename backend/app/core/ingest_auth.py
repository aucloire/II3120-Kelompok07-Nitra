import json
import os
from secrets import compare_digest
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.core.config import app_env
from app.core.security import Principal, bearer_principal
from app.models.users import AppUser
from app.schemas.monitoring import SourceType


def _legacy_principal(role: str, supplied: str | None) -> Principal:
    if app_env() != "development":
        raise HTTPException(status_code=401, detail="Legacy API keys are disabled")
    environment_name = {
        "operator": "NITRA_OPERATOR_API_KEY",
        "manager": "NITRA_MANAGER_API_KEY",
        "ingest": "NITRA_INGEST_API_KEY",
    }[role]
    configured = os.getenv(environment_name, "")
    if len(configured) < 16:
        raise HTTPException(status_code=503, detail="Development API key is not configured")
    if supplied is None or not compare_digest(supplied, configured):
        raise HTTPException(status_code=401, detail="Invalid API key")
    return Principal(role=role, actor_user_id=None, actor_label=f"{role}_key")


def _authorized_user(
    required_role: str,
    authorization: str | None,
    key: str | None,
    db: Session,
    request: Request,
) -> Principal:
    if authorization is not None:
        principal = bearer_principal(authorization, db)
        if required_role == "manager" and principal.role != "manager":
            raise HTTPException(status_code=403, detail="Manager role required")
    else:
        principal = _legacy_principal(required_role, key)
    request.state.actor_label = principal.actor_label
    request.state.actor_role = principal.role
    return principal


def authorize_monitoring_read(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    x_operator_key: Annotated[str | None, Header(alias="X-Operator-Key")] = None,
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
) -> Principal:
    return _authorized_user("operator", authorization, x_operator_key, db, request)


def authorize_threshold_write(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    x_manager_key: Annotated[str | None, Header(alias="X-Manager-Key")] = None,
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
) -> Principal:
    return _authorized_user("manager", authorization, x_manager_key, db, request)


def require_bearer_user(
    db: Annotated[Session, Depends(get_db)],
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
) -> AppUser:
    if authorization is None:
        raise HTTPException(status_code=401, detail="Bearer token required")
    principal = bearer_principal(authorization, db)
    user = db.get(AppUser, principal.actor_user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid bearer token")
    return user


def _source_key(
    source_type: SourceType,
    identity: str,
    supplied: str | None,
) -> None:
    variable = (
        "NITRA_IOT_API_KEYS_JSON"
        if source_type is SourceType.IOT
        else "NITRA_SIMULATION_API_KEYS_JSON"
    )
    raw = os.getenv(variable, "")
    if source_type is SourceType.SIMULATION and app_env() != "development":
        raise HTTPException(status_code=403, detail="Simulation input is disabled")
    if raw:
        try:
            entries = json.loads(raw)
            if not isinstance(entries, dict) or not all(
                isinstance(k, str) and isinstance(v, str) and len(v) >= 16
                for k, v in entries.items()
            ):
                raise ValueError("Invalid source key mapping")
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=503, detail="Invalid source key configuration") from exc
        configured = entries.get(identity)
        if configured is None or supplied is None or not compare_digest(supplied, configured):
            raise HTTPException(status_code=401, detail="Invalid source credentials")
        return
    _legacy_principal("ingest", supplied)


def authorize_ingest(
    source_type: SourceType,
    device_key: str | None,
    operator_key: str | None,
    device_id: str | None = None,
    source_identifier: str | None = None,
    authorization: str | None = None,
    db: Session | None = None,
    request: Request | None = None,
) -> None:
    if source_type is SourceType.MANUAL:
        if authorization is not None:
            if db is None:
                raise HTTPException(status_code=503, detail="Database session is unavailable")
            principal = bearer_principal(authorization, db)
        else:
            principal = _legacy_principal("operator", operator_key)
        if request is not None:
            request.state.actor_label = principal.actor_label
            request.state.actor_role = principal.role
        return
    if authorization is not None:
        raise HTTPException(status_code=403, detail="Bearer token cannot impersonate a device")
    identity = device_id if source_type is SourceType.IOT else source_identifier
    if identity is None:
        raise HTTPException(status_code=422, detail="Missing source identity")
    _source_key(source_type, identity, device_key)
    if request is not None:
        request.state.actor_label = identity
        request.state.actor_role = source_type.value
