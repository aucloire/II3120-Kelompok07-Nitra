# backend/app/schemas/monitoring.py

"""Request/response contracts for Monitoring Ingestion."""

from datetime import datetime
from decimal import Decimal
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ParameterCode(str, Enum):
    DO = "DO"
    PH = "PH"
    TEMPERATURE = "TEMPERATURE"
    SALINITY = "SALINITY"


class SourceType(str, Enum):
    IOT = "iot"
    MANUAL = "manual"
    SIMULATION = "simulation"


EXPECTED_UNITS: dict[ParameterCode, str | None] = {
    ParameterCode.DO: "mg/L",
    ParameterCode.PH: None,
    ParameterCode.TEMPERATURE: "°C",
    ParameterCode.SALINITY: "ppt",
}


class MeasurementInput(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    parameter_code: ParameterCode = Field(alias="parameterCode")
    value: Decimal = Field(max_digits=10, decimal_places=3)
    unit: str | None = Field(..., max_length=16)

    @model_validator(mode="after")
    def verify_unit(self):
        expected = EXPECTED_UNITS[self.parameter_code]
        if self.unit != expected:
            label = "null" if expected is None else repr(expected)
            raise ValueError(f"Unit for {self.parameter_code.value} must be {label}")
        return self


class ReadingCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    device_id: str | None = Field(default=None, alias="deviceId", max_length=32)
    source_identifier: str | None = Field(
        default=None, alias="sourceIdentifier", max_length=80
    )
    source_type: SourceType = Field(alias="sourceType")
    recorded_at: datetime = Field(alias="recordedAt")
    measurements: list[MeasurementInput] = Field(min_length=1, max_length=4)

    @field_validator("recorded_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("recordedAt must include a timezone offset")
        return value

    @model_validator(mode="after")
    def verify_source_and_parameter_uniqueness(self):
        if self.source_type is SourceType.IOT:
            if not self.device_id:
                raise ValueError("deviceId is required for sourceType=iot")
            if self.source_identifier is not None:
                raise ValueError("sourceIdentifier is not used for sourceType=iot")
        else:
            if not self.source_identifier or not self.source_identifier.strip():
                raise ValueError("sourceIdentifier is required for manual/simulation")
            if self.device_id is not None:
                raise ValueError("deviceId is only accepted for sourceType=iot")

        codes = [item.parameter_code for item in self.measurements]
        if len(set(codes)) != len(codes):
            raise ValueError("Duplicate parameterCode in the same reading")
        return self


class ReadingAccepted(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    reading_id: str = Field(alias="readingId")
    received_at: datetime = Field(alias="receivedAt")
    validation_status: str = Field(alias="validationStatus")
