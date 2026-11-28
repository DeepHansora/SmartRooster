"""Pure Python scheduling engine package."""

from app.engine.scheduler import SchedulingEngine
from app.engine.validator import ConflictItem, ValidationEngine, ValidationResult
from app.engine.types import (
    BrandProcessSpec,
    BrandSpec,
    DailyCoverageRequirement,
    EmployeePreferenceSpec,
    EmployeeSkillSpec,
    EmployeeSpec,
    HolidayPolicySpec,
    LeaveSpec,
    OperatingDaySpec,
    PlannedAssignment,
    SchedulingInput,
    SchedulingResult,
    UnfilledRequirement,
    WeeklyOffSpec,
)

__all__ = [
    "SchedulingEngine",
    "ValidationEngine",
    "ConflictItem",
    "ValidationResult",
    "BrandSpec",
    "BrandProcessSpec",
    "OperatingDaySpec",
    "HolidayPolicySpec",
    "EmployeeSpec",
    "EmployeeSkillSpec",
    "WeeklyOffSpec",
    "LeaveSpec",
    "EmployeePreferenceSpec",
    "SchedulingInput",
    "DailyCoverageRequirement",
    "PlannedAssignment",
    "UnfilledRequirement",
    "SchedulingResult",
]
