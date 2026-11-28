"""Pydantic v2 schemas for pods, brands, processes, and brand-process configs."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ResourceMode = Literal["SINGLE_RESOURCE", "MULTI_RESOURCE"]


class PodCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    code: str = Field(min_length=1, max_length=30)
    description: str | None = None
    is_active: bool = True


class PodUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    code: str | None = Field(default=None, min_length=1, max_length=30)
    description: str | None = None
    is_active: bool | None = None


class PodResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    code: str
    description: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class BrandCreate(BaseModel):
    pod_id: int
    name: str = Field(min_length=1, max_length=120)
    code: str = Field(min_length=1, max_length=30)
    resource_mode: ResourceMode
    is_active: bool = True


class BrandUpdate(BaseModel):
    pod_id: int | None = None
    name: str | None = Field(default=None, min_length=1, max_length=120)
    code: str | None = Field(default=None, min_length=1, max_length=30)
    resource_mode: ResourceMode | None = None
    is_active: bool | None = None


class BrandResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    pod_id: int
    name: str
    code: str
    resource_mode: ResourceMode
    is_active: bool
    created_at: datetime
    updated_at: datetime


class ProcessCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    code: str = Field(min_length=1, max_length=30)
    description: str | None = None
    is_active: bool = True


class ProcessUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    code: str | None = Field(default=None, min_length=1, max_length=30)
    description: str | None = None
    is_active: bool | None = None


class ProcessResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    code: str
    description: str | None
    is_active: bool
    created_at: datetime


class BrandProcessCreate(BaseModel):
    brand_id: int
    process_id: int
    min_staff_required: int = Field(default=1, ge=0)
    target_staff: int | None = Field(default=None, ge=0)
    max_staff_allowed: int | None = Field(default=None, ge=0)
    allow_multi_process_same_employee: bool = False
    priority: int = 100
    is_active: bool = True

    @model_validator(mode="after")
    def validate_staff_bounds(self) -> BrandProcessCreate:
        if self.target_staff is not None and self.target_staff < self.min_staff_required:
            raise ValueError("target_staff must be >= min_staff_required")
        if self.max_staff_allowed is not None and self.max_staff_allowed < self.min_staff_required:
            raise ValueError("max_staff_allowed must be >= min_staff_required")
        if (
            self.target_staff is not None
            and self.max_staff_allowed is not None
            and self.target_staff > self.max_staff_allowed
        ):
            raise ValueError("target_staff must be <= max_staff_allowed")
        return self


class BrandProcessUpdate(BaseModel):
    min_staff_required: int | None = Field(default=None, ge=0)
    target_staff: int | None = Field(default=None, ge=0)
    max_staff_allowed: int | None = Field(default=None, ge=0)
    allow_multi_process_same_employee: bool | None = None
    priority: int | None = None
    is_active: bool | None = None


class BrandProcessResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    brand_id: int
    process_id: int
    min_staff_required: int
    target_staff: int | None
    max_staff_allowed: int | None
    allow_multi_process_same_employee: bool
    priority: int
    is_active: bool
    created_at: datetime
    updated_at: datetime
