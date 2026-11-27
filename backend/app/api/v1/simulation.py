"""Authenticated, opt-in hosted simulation and presenter control routes."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.core.config import hosted_enabled, presenter_ids
from app.core.ingest_auth import require_bearer_user
from app.models import AppUser
from app.services.simulation import advance, advance_hybrid_do, change_scenario, lock_state, status

router = APIRouter(prefix="/demo", tags=["Hosted demonstration"])
Database = Annotated[Session, Depends(get_db)]
User = Annotated[AppUser, Depends(require_bearer_user)]


class ScenarioChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["automatic", "stable", "decline", "hold", "recover"] | None = None
    paused: bool | None = None


def authorize(request: Request, user: AppUser, *, presenter: bool = False) -> None:
    if not hosted_enabled():
        raise HTTPException(status_code=404, detail="Hosted demonstration unavailable")
    if user.role not in {"manager", "operator"}:
        raise HTTPException(status_code=403, detail="Authorized demonstration account required")
    if presenter and user.id not in presenter_ids():
        raise HTTPException(status_code=403, detail="Presenter permission required")
    request.state.actor_label = user.username
    request.state.actor_role = user.role


@router.post("/tick")
def tick(request: Request, db: Database, user: User,
         pondId: Literal["P001", "P-HYBRID"] = "P001") -> dict:
    authorize(request, user)
    try:
        result = advance(db) if pondId == "P001" else advance_hybrid_do(db)
        db.commit()
        return result
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/control")
def get_control(request: Request, db: Database, user: User) -> dict:
    authorize(request, user, presenter=True)
    try:
        return status(db, lock_state(db))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.patch("/control")
def set_control(request: Request, payload: ScenarioChange, db: Database, user: User) -> dict:
    authorize(request, user, presenter=True)
    if payload.mode is None and payload.paused is None:
        raise HTTPException(status_code=422, detail="Choose a scenario or telemetry state")
    try:
        result = change_scenario(db, lock_state(db), user.id, mode=payload.mode, paused=payload.paused)
        db.commit()
        return result
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
