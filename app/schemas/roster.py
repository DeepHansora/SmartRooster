"""Pydantic v2 schemas for monthly roster generation and retrieval."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

RosterStatus = Literal["DRAFT", "PUBLISHED", "ARCHIVED"]
AssignmentSource = Literal["AUTO", "MANUAL"]
ConflictSeverity = Literal["ERROR", "WARNING"]


class RosterGenerateRequest(BaseModel):
    year: int = Field(ge=2020, le=2100)
    month: int = Field(ge=1, le=12)
    regenerate: bool = False
    generated_by: str | None = Field(default=None, max_length=120)
    notes: str | None = None


class RosterResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    year: int
    month: int
    version: int
    status: RosterStatus
    parent_roster_id: int | None
    has_blocking_conflicts: bool
    generated_by: str | None
    generated_at: datetime
    published_by: str | None
    published_at: datetime | None
    notes: str | None


class RosterDetailResponse(RosterResponse):
    assignment_count: int
    error_count: int
    warning_count: int


class RosterAssignmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    roster_id: int
    assignment_date: date
    employee_id: int
    brand_process_id: int
    assignment_source: AssignmentSource
    notes: str | None
    created_at: datetime
    updated_at: datetime


class RosterConflictResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    roster_id: int
    conflict_date: date
    brand_id: int | None
    brand_process_id: int | None
    employee_id: int | None
    conflict_type: str
    severity: ConflictSeverity
    reason: str
    created_at: datetime


class RosterAssignmentCreate(BaseModel):
    assignment_date: date
    employee_id: int
    brand_process_id: int
    notes: str | None = None


class RosterAssignmentReplace(BaseModel):
    employee_id: int
    notes: str | None = None


class RosterPublishRequest(BaseModel):
    published_by: str = Field(
        default="Operations Manager", min_length=1, max_length=120
    )


class RosterRepairResponse(BaseModel):
    roster_id: int
    before_errors: int
    after_errors: int
    before_warnings: int
    after_warnings: int
    repairs_applied: int
    has_blocking_conflicts: bool
