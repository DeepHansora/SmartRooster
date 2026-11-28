"""Pydantic v2 schemas for operating days, public holidays, and holiday policies."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

HolidayPolicyType = Literal["CLOSED", "OPEN_NORMAL", "OPEN_REDUCED"]


class OperatingDayUpsert(BaseModel):
    is_operating: bool = True
    min_staff_override: int | None = Field(default=None, ge=0)
    max_staff_override: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def validate_override_bounds(self) -> OperatingDayUpsert:
        if (
            self.min_staff_override is not None
            and self.max_staff_override is not None
            and self.max_staff_override < self.min_staff_override
        ):
            raise ValueError("max_staff_override must be >= min_staff_override")
        return self


class OperatingDayResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    brand_process_id: int
    day_of_week: int
    is_operating: bool
    min_staff_override: int | None
    max_staff_override: int | None


class PublicHolidayCreate(BaseModel):
    holiday_date: date
    name: str = Field(min_length=1, max_length=150)
    description: str | None = None


class PublicHolidayResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    holiday_date: date
    name: str
    description: str | None
    created_at: datetime


class HolidayPolicyUpsert(BaseModel):
    policy_type: HolidayPolicyType
    reduced_min_staff: int | None = Field(default=None, ge=0)
    reduced_max_staff: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def validate_reduced_bounds(self) -> HolidayPolicyUpsert:
        if (
            self.reduced_min_staff is not None
            and self.reduced_max_staff is not None
            and self.reduced_max_staff < self.reduced_min_staff
        ):
            raise ValueError("reduced_max_staff must be >= reduced_min_staff")
        return self


class BrandHolidayPolicyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    brand_id: int
    public_holiday_id: int
    policy_type: HolidayPolicyType
    reduced_min_staff: int | None
    reduced_max_staff: int | None


class BrandProcessHolidayPolicyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    brand_process_id: int
    public_holiday_id: int
    policy_type: HolidayPolicyType
    reduced_min_staff: int | None
    reduced_max_staff: int | None


class EffectiveHolidayPolicyResponse(BaseModel):
    brand_process_id: int
    holiday_date: date
    is_public_holiday: bool
    policy_type: HolidayPolicyType | None
    source: Literal["PROCESS_OVERRIDE", "BRAND_DEFAULT", "SYSTEM_FALLBACK", "NOT_A_HOLIDAY"]
    reduced_min_staff: int | None = None
    reduced_max_staff: int | None = None
