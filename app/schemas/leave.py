"""Pydantic v2 schemas for leave requests and status decisions."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

LeaveType = Literal["PLANNED_LEAVE", "COMP_OFF", "SICK_LEAVE"]
LeaveStatus = Literal["PENDING", "APPROVED", "REJECTED", "CANCELLED"]


class LeaveRequestCreate(BaseModel):
    employee_id: int
    leave_type: LeaveType
    start_date: date
    end_date: date
    reason: str | None = None

    @model_validator(mode="after")
    def validate_dates(self) -> LeaveRequestCreate:
        if self.end_date < self.start_date:
            raise ValueError("end_date must be >= start_date")
        return self


class LeaveDecision(BaseModel):
    decided_by: str = Field(min_length=1, max_length=120)
    reason: str | None = None


class LeaveRequestResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    employee_id: int
    leave_type: LeaveType
    start_date: date
    end_date: date
    status: LeaveStatus
    reason: str | None
    approved_by: str | None
    approved_at: datetime | None
    created_at: datetime
