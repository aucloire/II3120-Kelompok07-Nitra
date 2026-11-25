from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


WIB = timezone(timedelta(hours=7))


class ContextPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    commodity: str | None = Field(default=None, min_length=1, max_length=60)
    culture_stage: str | None = Field(default=None, alias="cultureStage", min_length=1, max_length=60)
    stocking_date: date | None = Field(default=None, alias="stockingDate")
    feeding_frequency_per_day: int | None = Field(
        default=None, alias="feedingFrequencyPerDay", ge=0, le=24, strict=True
    )
    estimated_biomass_kg: Decimal | None = Field(
        default=None, alias="estimatedBiomassKg", ge=0, max_digits=10, decimal_places=2
    )
    last_feeding_at: datetime | None = Field(default=None, alias="lastFeedingAt")
    aerator_status: Literal["unknown", "on", "off"] | None = Field(
        default=None, alias="aeratorStatus"
    )

    @field_validator("commodity", "culture_stage")
    @classmethod
    def require_nonblank(cls, value: str | None) -> str | None:
        if value is not None:
            value = value.strip()
            if not value:
                raise ValueError("Value must not be blank")
        return value

    @field_validator("stocking_date")
    @classmethod
    def validate_stocking_date(cls, value: date | None) -> date | None:
        if value is not None and value > datetime.now(WIB).date():
            raise ValueError("stockingDate must not be in the future")
        return value

    @field_validator("last_feeding_at")
    @classmethod
    def validate_feeding_at(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("lastFeedingAt must include a timezone offset")
        if value > datetime.now(timezone.utc) + timedelta(minutes=5):
            raise ValueError("lastFeedingAt must not be in the future")
        return value

    @model_validator(mode="after")
    def validate_update(self):
        if not self.model_fields_set:
            raise ValueError("At least one context field is required")
        if "aerator_status" in self.model_fields_set and self.aerator_status is None:
            raise ValueError("aeratorStatus cannot be null; use 'unknown'")
        return self


class ContextResponse(BaseModel):
    pondId: str
    commodity: str | None
    cultureStage: str | None
    stockingDate: date | None
    cultivationDay: int | None
    feedingFrequencyPerDay: int | None
    estimatedBiomassKg: float | None
    lastFeedingAt: datetime | None
    aeratorStatus: Literal["unknown", "on", "off"]
    aeratorStatusSource: Literal["unavailable", "manual_report"]
    updatedAt: datetime | None
