from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.core.ingest_auth import require_bearer_user
from app.models.users import AppUser
from app.schemas.auth import UserIdentity

router = APIRouter(prefix="/staff", tags=["Field Assignments"])


@router.get("/operators", response_model=list[UserIdentity])
def list_operators(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[AppUser, Depends(require_bearer_user)],
) -> list[dict]:
    if user.role != "manager":
        raise HTTPException(status_code=403, detail="Manager role required")
    operators = db.scalars(select(AppUser).where(
        AppUser.role == "operator", AppUser.is_active.is_(True)
    ).order_by(AppUser.username))
    return [{"userId": operator.id, "username": operator.username, "role": operator.role} for operator in operators]
