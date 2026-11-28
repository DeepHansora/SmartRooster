"""Pure in-memory unit tests for the independent ValidationEngine."""

from __future__ import annotations

from datetime import date

from app.engine.types import (
    BrandProcessSpec,
    BrandSpec,
    EmployeePreferenceSpec,
    EmployeeSkillSpec,
    EmployeeSpec,
    HolidayPolicySpec,
    LeaveSpec,
    OperatingDaySpec,
    PlannedAssignment,
    SchedulingInput,
    WeeklyOffSpec,
)
from app.engine.validator import ValidationEngine


def _mon_only_op_days(*bp_ids: int) -> tuple[OperatingDaySpec, ...]:
    return tuple(
        OperatingDaySpec(bp_id, dow, is_operating=(dow == 0))
        for bp_id in bp_ids
        for dow in range(7)
    )


def test_valid_roster_produces_zero_conflicts_and_is_deterministic() -> None:
    data = SchedulingInput(
        year=2026,
        month=11,
        brands=(BrandSpec(1, "B1", "Brand 1", "MULTI_RESOURCE"),),
        brand_processes=(
            BrandProcessSpec(10, 1, 100, min_staff_required=1, target_staff=1, max_staff_allowed=2),
        ),
        operating_days=_mon_only_op_days(10),
        employees=(EmployeeSpec(1, "E1", "Alice"),),
        skills=(EmployeeSkillSpec(1, 10),),
    )
    mondays = [date(2026, 11, d) for d in (2, 9, 16, 23, 30)]
    assignments = [PlannedAssignment(d, 1, 10, 1) for d in mondays]

    validator = ValidationEngine()
    r1 = validator.validate(data, assignments)
    r2 = validator.validate(data, list(reversed(assignments)))

    assert r1.has_blocking_conflicts is False
    assert r1.conflicts == []
    assert r1.conflicts == r2.conflicts


def test_partial_under_coverage_target_warning_and_over_coverage() -> None:
    data = SchedulingInput(
        year=2026,
        month=11,
        brands=(BrandSpec(1, "B1", "Brand 1", "MULTI_RESOURCE"),),
        brand_processes=(
            BrandProcessSpec(10, 1, 100, min_staff_required=2, target_staff=3, max_staff_allowed=3),
        ),
        operating_days=_mon_only_op_days(10),
        employees=(
            EmployeeSpec(1, "E1", "Alice"),
            EmployeeSpec(2, "E2", "Bob"),
            EmployeeSpec(3, "E3", "Carol"),
            EmployeeSpec(4, "E4", "Dave"),
        ),
        skills=tuple(EmployeeSkillSpec(e, 10) for e in (1, 2, 3, 4)),
    )
    assignments = [
        # Nov 2: 1 assigned (< min 2 -> UNDER_COVERAGE ERROR)
        PlannedAssignment(date(2026, 11, 2), 1, 10, 1),
        # Nov 9: 2 assigned (>= min 2, < target 3 -> BELOW_TARGET_STAFF WARNING)
        PlannedAssignment(date(2026, 11, 9), 1, 10, 1),
        PlannedAssignment(date(2026, 11, 9), 2, 10, 1),
        # Nov 16: 4 assigned (> max 3 -> OVER_COVERAGE ERROR)
        PlannedAssignment(date(2026, 11, 16), 1, 10, 1),
        PlannedAssignment(date(2026, 11, 16), 2, 10, 1),
        PlannedAssignment(date(2026, 11, 16), 3, 10, 1),
        PlannedAssignment(date(2026, 11, 16), 4, 10, 1),
        # Nov 23, 30: 3 assigned (exact target)
        *[PlannedAssignment(d, e, 10, 1) for d in (date(2026, 11, 23), date(2026, 11, 30)) for e in (1, 2, 3)],
    ]

    res = ValidationEngine().validate(data, assignments)
    assert res.has_blocking_conflicts is True
    types_by_date = {(c.conflict_date, c.conflict_type, c.severity) for c in res.conflicts}
    assert (date(2026, 11, 2), "UNDER_COVERAGE", "ERROR") in types_by_date
    assert (date(2026, 11, 9), "BELOW_TARGET_STAFF", "WARNING") in types_by_date
    assert (date(2026, 11, 16), "OVER_COVERAGE", "ERROR") in types_by_date


def test_single_resource_vs_multi_resource_and_multi_process_rules() -> None:
    data = SchedulingInput(
        year=2026,
        month=11,
        brands=(
            BrandSpec(1, "B1", "Single Brand", "SINGLE_RESOURCE"),
            BrandSpec(2, "B2", "Multi Brand", "MULTI_RESOURCE"),
        ),
        brand_processes=(
            BrandProcessSpec(10, 1, 100, min_staff_required=1, allow_multi_process_same_employee=False),
            BrandProcessSpec(20, 1, 200, min_staff_required=1, allow_multi_process_same_employee=False),
            BrandProcessSpec(30, 2, 100, min_staff_required=2),
        ),
        operating_days=_mon_only_op_days(10, 20, 30),
        employees=(
            EmployeeSpec(1, "E1", "Alice"),
            EmployeeSpec(2, "E2", "Bob"),
            EmployeeSpec(3, "E3", "Carol"),
            EmployeeSpec(4, "E4", "Dave"),
        ),
        skills=(
            EmployeeSkillSpec(1, 10),
            EmployeeSkillSpec(1, 20),
            EmployeeSkillSpec(2, 20),
            EmployeeSkillSpec(3, 30),
            EmployeeSkillSpec(4, 30),
        ),
    )
    assignments = [
        # Nov 2: 2 distinct employees on SINGLE_RESOURCE brand 1 -> SINGLE_RESOURCE_VIOLATION
        PlannedAssignment(date(2026, 11, 2), 1, 10, 1),
        PlannedAssignment(date(2026, 11, 2), 2, 20, 1),
        # Nov 9: 1 employee on 2 processes of brand 1 when allow_multi_process=False -> MULTI_PROCESS_VIOLATION
        PlannedAssignment(date(2026, 11, 9), 1, 10, 1),
        PlannedAssignment(date(2026, 11, 9), 1, 20, 1),
        # Multi-resource brand 2 valid with 2 distinct employees on Nov 2 & Nov 9
        PlannedAssignment(date(2026, 11, 2), 3, 30, 2),
        PlannedAssignment(date(2026, 11, 2), 4, 30, 2),
        PlannedAssignment(date(2026, 11, 9), 3, 30, 2),
        PlannedAssignment(date(2026, 11, 9), 4, 30, 2),
    ]

    res = ValidationEngine().validate(data, assignments)
    assert any(
        c.conflict_date == date(2026, 11, 2)
        and c.conflict_type == "SINGLE_RESOURCE_VIOLATION"
        and c.brand_id == 1
        and c.severity == "ERROR"
        for c in res.conflicts
    )
    assert any(
        c.conflict_date == date(2026, 11, 9)
        and c.conflict_type == "MULTI_PROCESS_VIOLATION"
        and c.brand_id == 1
        and c.employee_id == 1
        and c.severity == "ERROR"
        for c in res.conflicts
    )
    assert not any(c.brand_id == 2 and c.conflict_date in (date(2026, 11, 2), date(2026, 11, 9)) for c in res.conflicts)


def test_cross_brand_missing_skill_leave_and_weekly_off_conflicts() -> None:
    data = SchedulingInput(
        year=2026,
        month=11,
        brands=(
            BrandSpec(1, "B1", "Brand 1", "SINGLE_RESOURCE"),
            BrandSpec(2, "B2", "Brand 2", "SINGLE_RESOURCE"),
        ),
        brand_processes=(
            BrandProcessSpec(10, 1, 100, min_staff_required=1),
            BrandProcessSpec(20, 2, 100, min_staff_required=1),
        ),
        operating_days=_mon_only_op_days(10, 20),
        employees=(
            EmployeeSpec(1, "E1", "Alice", allow_cross_brand_same_day=False),
            EmployeeSpec(2, "E2", "Bob"),
        ),
        skills=(
            EmployeeSkillSpec(1, 10),
            EmployeeSkillSpec(1, 20),
            # Employee 2 has NO skill for 10 or 20
        ),
        weekly_offs=(
            WeeklyOffSpec(1, day_of_week=0, effective_from=date(2026, 11, 9)),  # Off Mondays from Nov 9
        ),
        leaves=(
            LeaveSpec(1, date(2026, 11, 2), date(2026, 11, 2), status="APPROVED"),
        ),
        preferences=(
            EmployeePreferenceSpec(1, preferred_brand_id=1, preferred_off_day=0),
        ),
    )
    assignments = [
        # Nov 2: Emp 1 on APPROVED leave + cross-brand double booking
        PlannedAssignment(date(2026, 11, 2), 1, 10, 1),
        PlannedAssignment(date(2026, 11, 2), 1, 20, 2),
        # Nov 9: Emp 1 on weekly off; Emp 2 unqualified for bp 20
        PlannedAssignment(date(2026, 11, 9), 1, 10, 1),
        PlannedAssignment(date(2026, 11, 9), 2, 20, 2),
    ]

    res = ValidationEngine().validate(data, assignments)
    found = {(c.conflict_date, c.conflict_type, c.severity, c.brand_id) for c in res.conflicts}
    assert (date(2026, 11, 2), "LEAVE_CONFLICT", "ERROR", None) in found
    assert (date(2026, 11, 2), "CROSS_BRAND_DOUBLE_BOOKING", "ERROR", None) in found
    assert (date(2026, 11, 9), "WEEKLY_OFF_CONFLICT", "ERROR", None) in found
    assert (date(2026, 11, 9), "UNQUALIFIED_EMPLOYEE", "ERROR", 2) in found
    # Soft preference mismatch is WARNING only
    assert (date(2026, 11, 2), "SOFT_PREFERENCE_MISMATCH", "WARNING", None) in found


def test_consecutive_work_days_with_prior_month_carryover() -> None:
    data = SchedulingInput(
        year=2026,
        month=11,
        brands=(BrandSpec(1, "B1", "Brand 1", "SINGLE_RESOURCE"),),
        brand_processes=(BrandProcessSpec(10, 1, 100, min_staff_required=1),),
        operating_days=tuple(OperatingDaySpec(10, dow, is_operating=(dow == 6)) for dow in range(7)),
        employees=(EmployeeSpec(1, "E1", "Alice", max_consecutive_work_days=6),),
        skills=(EmployeeSkillSpec(1, 10),),
        prior_consecutive_work_days={1: 6},
    )
    # Assigning on Nov 1 makes streak = 7 > 6
    res = ValidationEngine().validate(data, [PlannedAssignment(date(2026, 11, 1), 1, 10, 1)])
    assert any(
        c.conflict_date == date(2026, 11, 1)
        and c.conflict_type == "MAX_CONSECUTIVE_DAYS"
        and c.employee_id == 1
        and c.brand_id is None
        and c.severity == "ERROR"
        for c in res.conflicts
    )


def test_closed_operating_day_and_holiday_precedence_conflicts() -> None:
    h_date = date(2026, 11, 2)
    data = SchedulingInput(
        year=2026,
        month=11,
        brands=(BrandSpec(1, "B1", "Brand 1", "MULTI_RESOURCE"),),
        brand_processes=(
            BrandProcessSpec(10, 1, 100, min_staff_required=1),
            BrandProcessSpec(20, 1, 200, min_staff_required=1),
        ),
        operating_days=(
            *_mon_only_op_days(10),
            OperatingDaySpec(20, 0, is_operating=True),
            OperatingDaySpec(20, 1, is_operating=False),  # Tuesday closed
        ),
        public_holidays=frozenset({h_date}),
        brand_holiday_policies={(1, h_date): HolidayPolicySpec(h_date, "OPEN_NORMAL")},
        bp_holiday_policies={(10, h_date): HolidayPolicySpec(h_date, "CLOSED")},
        employees=(EmployeeSpec(1, "E1", "Alice"), EmployeeSpec(2, "E2", "Bob")),
        skills=(EmployeeSkillSpec(1, 10), EmployeeSkillSpec(2, 20)),
    )
    assignments = [
        # Nov 2: bp 10 overridden to CLOSED -> HOLIDAY_CONFLICT
        PlannedAssignment(h_date, 1, 10, 1),
        # Nov 2: bp 20 inherits brand OPEN_NORMAL -> valid!
        PlannedAssignment(h_date, 2, 20, 1),
        # Nov 3 (Tuesday): bp 20 is closed -> NON_OPERATING_DAY
        PlannedAssignment(date(2026, 11, 3), 2, 20, 1),
    ]

    res = ValidationEngine().validate(data, assignments)
    found = {(c.conflict_date, c.conflict_type, c.brand_process_id) for c in res.conflicts}
    assert (h_date, "HOLIDAY_CONFLICT", 10) in found
    assert (date(2026, 11, 3), "NON_OPERATING_DAY", 20) in found
    assert not any(c.conflict_date == h_date and c.brand_process_id == 20 and c.severity == "ERROR" for c in res.conflicts)


def test_open_reduced_holiday_validation_and_no_target_warning() -> None:
    h_date = date(2026, 11, 2)
    data = SchedulingInput(
        year=2026,
        month=11,
        brands=(BrandSpec(1, "B1", "Brand 1", "MULTI_RESOURCE"),),
        brand_processes=(
            BrandProcessSpec(10, 1, 100, min_staff_required=2, target_staff=3, max_staff_allowed=3),
        ),
        operating_days=_mon_only_op_days(10),
        public_holidays=frozenset({h_date}),
        brand_holiday_policies={
            (1, h_date): HolidayPolicySpec(h_date, "OPEN_REDUCED", reduced_min_staff=1, reduced_max_staff=2)
        },
        employees=(EmployeeSpec(1, "E1", "Alice"), EmployeeSpec(2, "E2", "Bob"), EmployeeSpec(3, "E3", "Carol")),
        skills=tuple(EmployeeSkillSpec(e, 10) for e in (1, 2, 3)),
    )
    # Valid OPEN_REDUCED on Nov 2 with 1 staff (no UNDER_COVERAGE, no BELOW_TARGET_STAFF)
    # Normal Mondays Nov 9..30 with 3 staff
    assignments = [
        PlannedAssignment(h_date, 1, 10, 1),
        *[PlannedAssignment(d, e, 10, 1) for d in (date(2026, 11, 9), date(2026, 11, 16), date(2026, 11, 23), date(2026, 11, 30)) for e in (1, 2, 3)],
    ]
    res_ok = ValidationEngine().validate(data, assignments)
    assert res_ok.conflicts == []

    # Exceeding reduced_max_staff=2 on Nov 2 triggers OVER_COVERAGE
    res_over = ValidationEngine().validate(
        data, [*assignments, PlannedAssignment(h_date, 2, 10, 1), PlannedAssignment(h_date, 3, 10, 1)]
    )
    assert any(c.conflict_date == h_date and c.conflict_type == "OVER_COVERAGE" and c.severity == "ERROR" for c in res_over.conflicts)


def test_duplicate_assignment_and_pending_leave_warning() -> None:
    data = SchedulingInput(
        year=2026,
        month=11,
        brands=(BrandSpec(1, "B1", "Brand 1", "MULTI_RESOURCE"),),
        brand_processes=(BrandProcessSpec(10, 1, 100, min_staff_required=2, max_staff_allowed=2),),
        operating_days=tuple(OperatingDaySpec(10, dow, is_operating=(dow == 0 and False)) for dow in range(7)),
        employees=(EmployeeSpec(1, "E1", "Alice"),),
        skills=(EmployeeSkillSpec(1, 10),),
        leaves=(LeaveSpec(1, date(2026, 11, 2), date(2026, 11, 2), status="PENDING"),),
    )
    # Override Nov 2 (Monday) as operating
    data = SchedulingInput(
        year=2026,
        month=11,
        brands=data.brands,
        brand_processes=data.brand_processes,
        operating_days=tuple(OperatingDaySpec(10, dow, is_operating=(dow == 0)) for dow in range(7)),
        employees=data.employees,
        skills=data.skills,
        leaves=data.leaves,
    )
    # Duplicate assignment for Emp 1 on Nov 2 should NOT satisfy min_staff=2
    assignments = [
        PlannedAssignment(date(2026, 11, 2), 1, 10, 1),
        PlannedAssignment(date(2026, 11, 2), 1, 10, 1),
    ]
    res = ValidationEngine().validate(data, assignments)
    found = {(c.conflict_date, c.conflict_type, c.severity) for c in res.conflicts}
    assert (date(2026, 11, 2), "DUPLICATE_ASSIGNMENT", "ERROR") in found
    assert (date(2026, 11, 2), "UNDER_COVERAGE", "ERROR") in found
    assert (date(2026, 11, 2), "PENDING_LEAVE_NOTICE", "WARNING") in found

