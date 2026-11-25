from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.core.ingest_auth import require_bearer_user
from app.models.users import AppUser
from app.schemas.notifications import NotificationFeed, NotificationReadRequest
from app.services.notifications import get_notifications, mark_notifications_read

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("", response_model=NotificationFeed)
def read_notifications(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[AppUser, Depends(require_bearer_user)],
    response: Response,
    kind: Literal["all", "alert", "command", "treatment"] = "all",
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return get_notifications(db, user, kind)


@router.post("/read", status_code=204, response_class=Response)
def read_receipts(
    payload: NotificationReadRequest,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[AppUser, Depends(require_bearer_user)],
) -> Response:
    mark_notifications_read(db, user, payload.notificationIds)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})
