from datetime import datetime, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Pond, Threshold
from app.schemas.monitoring import EXPECTED_UNITS, ParameterCode
from app.schemas.thresholds import ThresholdPatchRequest
from app.services.monitoring import PLAUSIBLE_RANGES


def _require_pond(db: Session, pond_id: str) -> Pond:
    pond = db.get(Pond, pond_id)
    if pond is None:
        raise HTTPException(status_code=404, detail="Pond not found")
    return pond


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _format_row(row: Threshold) -> dict:
    return {
        "parameterCode": row.parameter_code,
        "minValue": float(row.min_value) if row.min_value is not None else None,
        "maxValue": float(row.max_value) if row.max_value is not None else None,
        "unit": EXPECTED_UNITS[ParameterCode(row.parameter_code)],
    }


def _response(pond_id: str, rows: list[Threshold]) -> dict:
    order = {code.value: i for i, code in enumerate(ParameterCode)}
    rows = sorted(rows, key=lambda row: order[row.parameter_code])
    return {
        "pondId": pond_id,
        "thresholds": [_format_row(row) for row in rows],
        "updatedAt": max((_as_utc(row.updated_at) for row in rows), default=None),
    }


def get_thresholds(db: Session, pond_id: str) -> dict:
    _require_pond(db, pond_id)
    rows = list(db.scalars(select(Threshold).where(Threshold.pond_id == pond_id)))
    return _response(pond_id, rows)


def patch_thresholds(
    db: Session, pond_id: str, payload: ThresholdPatchRequest,
    actor_user_id: str | None = None,
) -> dict:
    pond = _require_pond(db, pond_id)
    if not pond.is_active:
        raise HTTPException(status_code=409, detail="Pond is inactive")

    rows = list(
        db.scalars(
            select(Threshold)
            .where(Threshold.pond_id == pond_id)
            .with_for_update()
        )
    )
    existing = {row.parameter_code: row for row in rows}
    changes: list[tuple[ParameterCode, Decimal | None, Decimal | None]] = []
    for item in payload.thresholds:
        row = existing.get(item.parameter_code.value)
        min_value = (
            item.min_value
            if "min_value" in item.model_fields_set
            else (row.min_value if row is not None else None)
        )
        max_value = (
            item.max_value
            if "max_value" in item.model_fields_set
            else (row.max_value if row is not None else None)
        )
        if min_value is None and max_value is None:
            raise HTTPException(status_code=422, detail="At least one bound is required")
        if min_value is not None and max_value is not None and min_value > max_value:
            raise HTTPException(status_code=422, detail="minValue must not exceed maxValue")
        low, high = PLAUSIBLE_RANGES[item.parameter_code]
        for bound in (min_value, max_value):
            if bound is not None and not low <= bound <= high:
                raise HTTPException(status_code=422, detail="Threshold outside plausible range")
        changes.append((item.parameter_code, min_value, max_value))

    updated_at = datetime.now(timezone.utc)
    changed_rows: list[Threshold] = []
    for code, min_value, max_value in changes:
        row = existing.get(code.value)
        if row is None:
            row = Threshold(pond_id=pond_id, parameter_code=code.value)
            db.add(row)
        row.min_value = min_value
        row.max_value = max_value
        row.unit = EXPECTED_UNITS[code]
        row.updated_at = updated_at
        row.updated_by_id = actor_user_id
        changed_rows.append(row)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Conflicting threshold update") from exc
    for row in changed_rows:
        db.refresh(row)
    return {**_response(pond_id, changed_rows), "updatedBy": actor_user_id}
