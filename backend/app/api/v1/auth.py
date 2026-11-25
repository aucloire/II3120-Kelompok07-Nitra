from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.api.v1.invitations import router as invitation_router
from app.core.ingest_auth import require_bearer_user
from app.core.security import create_access_token, verify_password
from app.models.users import AppUser
from app.schemas.auth import LoginRequest, TokenResponse, UserIdentity

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    db: Annotated[Session, Depends(get_db)],
    response: Response,
) -> dict:
    user = db.scalar(select(AppUser).where(AppUser.username == payload.username.strip().lower()))
    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid username or password")
    token, expires_in = create_access_token(user)
    response.headers["Cache-Control"] = "no-store"
    return {"accessToken": token, "expiresIn": expires_in, "role": user.role}


@router.get("/me", response_model=UserIdentity)
def me(user: Annotated[AppUser, Depends(require_bearer_user)]) -> dict:
    return {"userId": user.id, "username": user.username, "role": user.role}


router.include_router(invitation_router)
