from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Pond, PondContext
from app.schemas.context import WIB, ContextPatch


def _pond(db: Session, pond_id: str) -> Pond:
    pond = db.get(Pond, pond_id)
    if pond is None:
        raise HTTPException(status_code=404, detail="Pond not found")
    return pond


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _response(pond: Pond, context: PondContext | None) -> dict:
    stocking_date = context.stocking_date if context else None
    today = datetime.now(WIB).date()
    cultivation_day = (today - stocking_date).days + 1 if stocking_date and stocking_date <= today else None
    return {
        "pondId": pond.id,
        "commodity": pond.commodity,
        "cultureStage": context.culture_stage if context else None,
        "stockingDate": stocking_date,
        "cultivationDay": cultivation_day,
        "feedingFrequencyPerDay": context.feeding_frequency_per_day if context else None,
        "estimatedBiomassKg": (
            float(context.estimated_biomass_kg)
            if context and context.estimated_biomass_kg is not None
            else None
        ),
        "lastFeedingAt": _utc(context.last_feeding_at) if context else None,
        "aeratorStatus": context.aerator_status if context else "unknown",
        "aeratorStatusSource": context.aerator_status_source if context else "unavailable",
        "updatedAt": _utc(context.updated_at) if context else None,
    }


def get_pond_context(db: Session, pond_id: str) -> dict:
    pond = _pond(db, pond_id)
    context = db.get(PondContext, pond_id)
    return _response(pond, context)


def patch_pond_context(db: Session, pond_id: str, payload: ContextPatch) -> dict:
    pond = _pond(db, pond_id)
    if not pond.is_active:
        raise HTTPException(status_code=409, detail="Pond is inactive")

    context = db.get(PondContext, pond_id)
    if context is None:
        context = PondContext(pond_id=pond_id)
        db.add(context)

    updates = payload.model_dump(exclude_unset=True)
    if updates.get("last_feeding_at") is not None:
        updates["last_feeding_at"] = updates["last_feeding_at"].astimezone(timezone.utc)
    if "commodity" in updates:
        pond.commodity = updates.pop("commodity")
    for name, value in updates.items():
        setattr(context, name, value)
    if "aerator_status" in payload.model_fields_set:
        context.aerator_status_source = "manual_report"
    context.updated_at = datetime.now(timezone.utc)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Conflicting pond context update") from exc
    db.refresh(pond)
    db.refresh(context)
    return _response(pond, context)
