"""Pure Python data structures for the SmartRoster scheduling engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Literal

ResourceMode = Literal["SINGLE_RESOURCE", "MULTI_RESOURCE"]
HolidayPolicyType = Literal["CLOSED", "OPEN_NORMAL", "OPEN_REDUCED"]
LeaveStatus = Literal["PENDING", "APPROVED", "REJECTED", "CANCELLED"]


@dataclass(frozen=True)
class BrandSpec:
    brand_id: int
    code: str
    name: str
    resource_mode: ResourceMode
    is_active: bool = True


@dataclass(frozen=True)
class BrandProcessSpec:
    brand_process_id: int
    brand_id: int
    process_id: int
    min_staff_required: int = 1
    target_staff: int | None = None
    max_staff_allowed: int | None = None
    allow_multi_process_same_employee: bool = False
    priority: int = 100
    is_active: bool = True


@dataclass(frozen=True)
class OperatingDaySpec:
    brand_process_id: int
    day_of_week: int  # 0=Monday .. 6=Sunday
    is_operating: bool = True
    min_staff_override: int | None = None
    max_staff_override: int | None = None


@dataclass(frozen=True)
class HolidayPolicySpec:
    holiday_date: date
    policy_type: HolidayPolicyType
    reduced_min_staff: int | None = None
    reduced_max_staff: int | None = None


@dataclass(frozen=True)
class EmployeeSpec:
    employee_id: int
    employee_code: str
    full_name: str
    allow_cross_brand_same_day: bool = False
    max_consecutive_work_days: int = 6
    is_active: bool = True


@dataclass(frozen=True)
class EmployeeSkillSpec:
    employee_id: int
    brand_process_id: int
    is_primary: bool = False
    skill_rank: int = 1
    is_active: bool = True


@dataclass(frozen=True)
class WeeklyOffSpec:
    employee_id: int
    day_of_week: int  # 0=Monday .. 6=Sunday
    effective_from: date = date(2000, 1, 1)
    effective_to: date | None = None


@dataclass(frozen=True)
class LeaveSpec:
    employee_id: int
    start_date: date
    end_date: date
    status: LeaveStatus
    leave_type: str = "PLANNED_LEAVE"


@dataclass(frozen=True)
class EmployeePreferenceSpec:
    employee_id: int
    preferred_brand_id: int | None = None
    preferred_off_day: int | None = None
    max_work_days_per_week_pref: int | None = None


@dataclass(frozen=True)
class SchedulingInput:
    year: int
    month: int
    brands: tuple[BrandSpec, ...]
    brand_processes: tuple[BrandProcessSpec, ...]
    employees: tuple[EmployeeSpec, ...]
    operating_days: tuple[OperatingDaySpec, ...] = ()
    public_holidays: frozenset[date] = frozenset()
    brand_holiday_policies: dict[tuple[int, date], HolidayPolicySpec] = field(
        default_factory=dict
    )
    bp_holiday_policies: dict[tuple[int, date], HolidayPolicySpec] = field(
        default_factory=dict
    )
    default_holiday_policy: HolidayPolicyType = "CLOSED"
    skills: tuple[EmployeeSkillSpec, ...] = ()
    weekly_offs: tuple[WeeklyOffSpec, ...] = ()
    leaves: tuple[LeaveSpec, ...] = ()
    preferences: tuple[EmployeePreferenceSpec, ...] = ()
    prior_consecutive_work_days: dict[int, int] = field(default_factory=dict)


@dataclass(frozen=True)
class DailyCoverageRequirement:
    assignment_date: date
    brand_id: int
    brand_process_id: int
    min_staff: int
    target_staff: int | None
    max_staff: int | None
    priority: int


@dataclass(frozen=True)
class PlannedAssignment:
    assignment_date: date
    employee_id: int
    brand_process_id: int
    brand_id: int


@dataclass(frozen=True)
class UnfilledRequirement:
    conflict_date: date
    brand_id: int
    brand_process_id: int
    required_min_staff: int
    assigned_staff: int
    reason: str


@dataclass(frozen=True)
class SchedulingResult:
    year: int
    month: int
    assignments: list[PlannedAssignment]
    unfilled_requirements: list[UnfilledRequirement]

    @property
    def is_complete(self) -> bool:
        return len(self.unfilled_requirements) == 0
