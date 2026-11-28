"""Pydantic v2 schemas for employees, skills, weekly offs, and preferences."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator


class EmployeeCreate(BaseModel):
    employee_code: str = Field(min_length=1, max_length=30)
    full_name: str = Field(min_length=1, max_length=150)
    email: str = Field(min_length=3, max_length=255)
    pod_id: int | None = None
    designation: str | None = Field(default=None, max_length=100)
    allow_cross_brand_same_day: bool = False
    max_consecutive_work_days: int = Field(default=6, ge=1, le=14)
    is_active: bool = True
    joined_on: date | None = None


class EmployeeUpdate(BaseModel):
    employee_code: str | None = Field(default=None, min_length=1, max_length=30)
    full_name: str | None = Field(default=None, min_length=1, max_length=150)
    email: str | None = Field(default=None, min_length=3, max_length=255)
    pod_id: int | None = None
    designation: str | None = Field(default=None, max_length=100)
    allow_cross_brand_same_day: bool | None = None
    max_consecutive_work_days: int | None = Field(default=None, ge=1, le=14)
    is_active: bool | None = None
    joined_on: date | None = None


class EmployeeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    employee_code: str
    full_name: str
    email: str
    pod_id: int | None
    designation: str | None
    allow_cross_brand_same_day: bool
    max_consecutive_work_days: int
    is_active: bool
    joined_on: date | None
    created_at: datetime
    updated_at: datetime


class EmployeeSkillCreate(BaseModel):
    brand_process_id: int
    is_primary: bool = False
    skill_rank: int = Field(default=1, ge=1, le=100)
    is_active: bool = True


class EmployeeSkillUpdate(BaseModel):
    is_primary: bool | None = None
    skill_rank: int | None = Field(default=None, ge=1, le=100)
    is_active: bool | None = None


class EmployeeSkillResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    employee_id: int
    brand_process_id: int
    is_primary: bool
    skill_rank: int
    is_active: bool
    created_at: datetime


class WeeklyOffCreate(BaseModel):
    day_of_week: int = Field(ge=0, le=6)
    effective_from: date = Field(default=date(2000, 1, 1))
    effective_to: date | None = None

    @model_validator(mode="after")
    def validate_dates(self) -> WeeklyOffCreate:
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("effective_to must be >= effective_from")
        return self


class WeeklyOffResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    employee_id: int
    day_of_week: int
    effective_from: date
    effective_to: date | None


class EmployeePreferenceUpsert(BaseModel):
    preferred_brand_id: int | None = None
    preferred_off_day: int | None = Field(default=None, ge=0, le=6)
    max_work_days_per_week_pref: int | None = Field(default=None, ge=1, le=7)
    notes: str | None = None


class EmployeePreferenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    employee_id: int
    preferred_brand_id: int | None
    preferred_off_day: int | None
    max_work_days_per_week_pref: int | None
    notes: str | None
