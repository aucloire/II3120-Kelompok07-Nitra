from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.monitoring import EXPECTED_UNITS, ParameterCode


class ThresholdPatchItem(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    parameter_code: ParameterCode = Field(alias="parameterCode")
    min_value: Decimal | None = Field(
        default=None, alias="minValue", max_digits=10, decimal_places=3
    )
    max_value: Decimal | None = Field(
        default=None, alias="maxValue", max_digits=10, decimal_places=3
    )
    unit: str | None = Field(default=None, max_length=16)

    @model_validator(mode="after")
    def validate_partial_update(self):
        if not {"min_value", "max_value"} & self.model_fields_set:
            raise ValueError("At least one of minValue or maxValue must be supplied")
        if "unit" in self.model_fields_set and self.unit != EXPECTED_UNITS[self.parameter_code]:
            raise ValueError("Unit does not match parameterCode")
        return self


class ThresholdPatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    thresholds: list[ThresholdPatchItem] = Field(min_length=1, max_length=4)

    @model_validator(mode="after")
    def validate_unique_parameters(self):
        codes = [item.parameter_code for item in self.thresholds]
        if len(set(codes)) != len(codes):
            raise ValueError("Duplicate parameterCode")
        return self


class ThresholdItem(BaseModel):
    parameterCode: ParameterCode
    minValue: float | None
    maxValue: float | None
    unit: str | None


class ThresholdResponse(BaseModel):
    pondId: str
    thresholds: list[ThresholdItem]
    updatedAt: datetime | None


class ThresholdPatchResponse(ThresholdResponse):
    updatedBy: str | None
