"""Pure in-memory unit tests for the deterministic SchedulingEngine."""

from __future__ import annotations

from datetime import date

from app.engine.scheduler import SchedulingEngine
from app.engine.types import (
    BrandProcessSpec,
    BrandSpec,
    EmployeePreferenceSpec,
    EmployeeSkillSpec,
    EmployeeSpec,
    HolidayPolicySpec,
    LeaveSpec,
    OperatingDaySpec,
    SchedulingInput,
    WeeklyOffSpec,
)


def _engine() -> SchedulingEngine:
    return SchedulingEngine()


def test_normal_allocation_and_determinism() -> None:
    """Identical inputs always produce identical assignments."""
    data = SchedulingInput(
        year=2026,
        month=11,
        brands=(BrandSpec(1, "B1", "Brand 1", "MULTI_RESOURCE"),),
        brand_processes=(
            BrandProcessSpec(
                brand_process_id=10,
                brand_id=1,
                process_id=100,
                min_staff_required=2,
                max_staff_allowed=2,
            ),
        ),
        employees=(
            EmployeeSpec(1, "E1", "Alice"),
            EmployeeSpec(2, "E2", "Bob"),
            EmployeeSpec(3, "E3", "Carol"),
        ),
        skills=(
            EmployeeSkillSpec(1, 10, is_primary=True, skill_rank=1),
            EmployeeSkillSpec(2, 10, is_primary=True, skill_rank=1),
            EmployeeSkillSpec(3, 10, is_primary=True, skill_rank=1),
        ),
    )

    r1 = _engine().generate(data)
    r2 = _engine().generate(data)

    assert r1.is_complete is True
    assert r1.assignments == r2.assignments
    assert len(r1.assignments) == 30 * 2  # Nov has 30 days, 2 staff/day


def test_target_and_maximum_staffing_respects_max() -> None:
    """Pass 1 fills min_staff, Pass 2 tops up toward target_staff without exceeding max_staff."""
    data = SchedulingInput(
        year=2026,
        month=11,
        brands=(BrandSpec(1, "B1", "Brand 1", "MULTI_RESOURCE"),),
        brand_processes=(
            BrandProcessSpec(
                brand_process_id=10,
                brand_id=1,
                process_id=100,
                min_staff_required=1,
                target_staff=4,
                max_staff_allowed=2,
            ),
        ),
        operating_days=tuple(
            OperatingDaySpec(10, dow, is_operating=(dow == 0)) for dow in range(7)
        ),
        employees=(
            EmployeeSpec(1, "E1", "Alice"),
            EmployeeSpec(2, "E2", "Bob"),
            EmployeeSpec(3, "E3", "Carol"),
        ),
        skills=(
            EmployeeSkillSpec(1, 10),
            EmployeeSkillSpec(2, 10),
            EmployeeSkillSpec(3, 10),
        ),
    )

    res = _engine().generate(data)
    assert res.is_complete is True
    # Only Mondays operate in Nov 2026 (2, 9, 16, 23, 30 -> 5 Mondays), capped at max_staff=2
    assert len(res.assignments) == 5 * 2


def test_constrained_first_ordering_preserves_scarce_employee() -> None:
    """A scarce specialist is saved for the constrained process instead of consumed on an abundant one."""
    # Day 2026-11-02 (Monday only)
    op_days = tuple(
        OperatingDaySpec(bp_id, dow, is_operating=(dow == 0))
        for bp_id in (10, 20)
        for dow in range(7)
    )
    data = SchedulingInput(
        year=2026,
        month=11,
        brands=(BrandSpec(1, "B1", "Brand 1", "MULTI_RESOURCE"),),
        brand_processes=(
            # Process 10 has higher priority (50) and 2 candidates (Emp 1 & Emp 2)
            BrandProcessSpec(10, 1, 100, min_staff_required=1, max_staff_allowed=1, priority=50),
            # Process 20 has lower priority (100) and ONLY 1 candidate (Emp 1)
            BrandProcessSpec(20, 1, 200, min_staff_required=1, max_staff_allowed=1, priority=100),
        ),
        operating_days=op_days,
        employees=(
            EmployeeSpec(1, "E1", "Versatile"),
            EmployeeSpec(2, "E2", "Specialist10"),
        ),
        skills=(
            EmployeeSkillSpec(1, 10),
            EmployeeSkillSpec(1, 20),
            EmployeeSkillSpec(2, 10),
        ),
    )

    res = _engine().generate(data)
    assert res.is_complete is True
    nov_2 = [a for a in res.assignments if a.assignment_date == date(2026, 11, 2)]
    assert {(a.brand_process_id, a.employee_id) for a in nov_2} == {(20, 1), (10, 2)}


def test_weekly_offs_and_approved_leave_override() -> None:
    """Employees on effective weekly off or APPROVED leave are never scheduled."""
    data = SchedulingInput(
        year=2026,
        month=11,
        brands=(BrandSpec(1, "B1", "Brand 1", "SINGLE_RESOURCE"),),
        brand_processes=(BrandProcessSpec(10, 1, 100, min_staff_required=1, max_staff_allowed=1),),
        employees=(EmployeeSpec(1, "E1", "OnlyEmp"),),
        skills=(EmployeeSkillSpec(1, 10),),
        weekly_offs=(
            WeeklyOffSpec(1, day_of_week=6, effective_from=date(2026, 1, 1)),  # Sundays
        ),
        leaves=(
            LeaveSpec(1, date(2026, 11, 10), date(2026, 11, 12), status="APPROVED"),
            LeaveSpec(1, date(2026, 11, 20), date(2026, 11, 20), status="PENDING"),
        ),
    )

    res = _engine().generate(data)
    assigned_dates = {a.assignment_date for a in res.assignments}
    # Never on Sunday (e.g. 2026-11-01, 2026-11-08)
    assert date(2026, 11, 1) not in assigned_dates
    assert date(2026, 11, 8) not in assigned_dates
    # Never on APPROVED leave (Nov 10..12)
    assert date(2026, 11, 10) not in assigned_dates
    assert date(2026, 11, 11) not in assigned_dates
    assert date(2026, 11, 12) not in assigned_dates
    # PENDING leave does NOT block scheduling
    assert date(2026, 11, 20) in assigned_dates
    # Unfilled requirements reported for Sundays + approved leave days
    assert res.is_complete is False
    unfilled_dates = {u.conflict_date for u in res.unfilled_requirements}
    assert date(2026, 11, 10) in unfilled_dates


def test_cross_brand_restriction_and_opt_in() -> None:
    """By default an employee cannot work 2 brands same day unless allow_cross_brand_same_day=True."""
    op_days = tuple(
        OperatingDaySpec(bp_id, dow, is_operating=(dow == 0))
        for bp_id in (10, 20)
        for dow in range(7)
    )
    base_kwargs = dict(
        year=2026,
        month=11,
        brands=(
            BrandSpec(1, "B1", "Brand 1", "SINGLE_RESOURCE"),
            BrandSpec(2, "B2", "Brand 2", "SINGLE_RESOURCE"),
        ),
        brand_processes=(
            BrandProcessSpec(10, 1, 100, min_staff_required=1, max_staff_allowed=1),
            BrandProcessSpec(20, 2, 100, min_staff_required=1, max_staff_allowed=1),
        ),
        operating_days=op_days,
        skills=(EmployeeSkillSpec(1, 10), EmployeeSkillSpec(1, 20)),
    )

    # Disallowed by default
    res_blocked = _engine().generate(
        SchedulingInput(**base_kwargs, employees=(EmployeeSpec(1, "E1", "One", allow_cross_brand_same_day=False),))
    )
    assert res_blocked.is_complete is False
    assert len(res_blocked.assignments) == 5  # Only 1 brand/Monday

    # Allowed when opted in
    res_allowed = _engine().generate(
        SchedulingInput(**base_kwargs, employees=(EmployeeSpec(1, "E1", "One", allow_cross_brand_same_day=True),))
    )
    assert res_allowed.is_complete is True
    assert len(res_allowed.assignments) == 10  # Both brands every Monday


def test_single_resource_brand_multi_process_same_employee() -> None:
    """SINGLE_RESOURCE brand allows 1 employee across multiple processes when configured, never 2 distinct employees."""
    op_days = tuple(
        OperatingDaySpec(bp_id, dow, is_operating=(dow == 0))
        for bp_id in (10, 20)
        for dow in range(7)
    )
    data = SchedulingInput(
        year=2026,
        month=11,
        brands=(BrandSpec(1, "B1", "Single Brand", "SINGLE_RESOURCE"),),
        brand_processes=(
            BrandProcessSpec(10, 1, 100, min_staff_required=1, allow_multi_process_same_employee=True),
            BrandProcessSpec(20, 1, 200, min_staff_required=1, allow_multi_process_same_employee=True),
        ),
        operating_days=op_days,
        employees=(
            EmployeeSpec(1, "E1", "Alice"),
            EmployeeSpec(2, "E2", "Bob"),
        ),
        skills=(
            EmployeeSkillSpec(1, 10),
            EmployeeSkillSpec(1, 20),
            EmployeeSkillSpec(2, 10),
            EmployeeSkillSpec(2, 20),
        ),
    )

    res = _engine().generate(data)
    assert res.is_complete is True
    # On every operating Monday, both processes must be handled by the SAME employee
    for d in (date(2026, 11, 2), date(2026, 11, 9)):
        day_emps = {a.employee_id for a in res.assignments if a.assignment_date == d}
        assert len(day_emps) == 1


def test_consecutive_workdays_and_prior_month_carryover() -> None:
    """Prior-month consecutive work streak prevents exceeding max_consecutive_work_days on day 1."""
    data = SchedulingInput(
        year=2026,
        month=11,
        brands=(BrandSpec(1, "B1", "Brand 1", "SINGLE_RESOURCE"),),
        brand_processes=(BrandProcessSpec(10, 1, 100, min_staff_required=1, max_staff_allowed=1),),
        operating_days=tuple(
            OperatingDaySpec(10, dow, is_operating=(dow in (6, 0))) for dow in range(7)  # Sun, Mon
        ),
        employees=(EmployeeSpec(1, "E1", "Alice", max_consecutive_work_days=6),),
        skills=(EmployeeSkillSpec(1, 10),),
        prior_consecutive_work_days={1: 6},  # Already worked 6 days ending Oct 31
    )

    res = _engine().generate(data)
    assigned_dates = {a.assignment_date for a in res.assignments}
    # Nov 1 (Sunday) must be skipped because streak=6 == max_consecutive_work_days
    assert date(2026, 11, 1) not in assigned_dates
    # After resting Nov 1, streak resets to 0 so Nov 2 (Monday) is eligible
    assert date(2026, 11, 2) in assigned_dates


def test_closed_holidays_and_preferences_never_override_mandatory_rules() -> None:
    """Closed holidays create no demand, and preferences never override weekly offs."""
    data = SchedulingInput(
        year=2026,
        month=11,
        brands=(BrandSpec(1, "B1", "Brand 1", "SINGLE_RESOURCE"),),
        brand_processes=(BrandProcessSpec(10, 1, 100, min_staff_required=1, max_staff_allowed=1),),
        operating_days=tuple(
            OperatingDaySpec(10, dow, is_operating=(dow == 0)) for dow in range(7)
        ),
        public_holidays=frozenset({date(2026, 11, 2)}),
        brand_holiday_policies={
            (1, date(2026, 11, 2)): HolidayPolicySpec(date(2026, 11, 2), "CLOSED")
        },
        employees=(EmployeeSpec(1, "E1", "Alice"),),
        skills=(EmployeeSkillSpec(1, 10),),
        weekly_offs=(WeeklyOffSpec(1, day_of_week=0),),  # Off every Monday
        preferences=(EmployeePreferenceSpec(1, preferred_brand_id=1, preferred_off_day=1),),
    )

    res = _engine().generate(data)
    # Nov 2 is CLOSED holiday -> no unfilled requirement emitted for Nov 2
    unfilled_dates = {u.conflict_date for u in res.unfilled_requirements}
    assert date(2026, 11, 2) not in unfilled_dates
    # Nov 9 is operating Monday, but Alice has mandatory weekly off on Monday -> unfilled, preference doesn't override
    assert date(2026, 11, 9) in unfilled_dates
    assert res.assignments == []


def test_multi_resource_brand_assigns_multiple_distinct_employees() -> None:
    """MULTI_RESOURCE brand assigns multiple distinct employees across processes on the same date."""
    op_days = tuple(
        OperatingDaySpec(bp_id, dow, is_operating=(dow == 0))
        for bp_id in (10, 20)
        for dow in range(7)
    )
    data = SchedulingInput(
        year=2026,
        month=11,
        brands=(BrandSpec(1, "B1", "Multi Brand", "MULTI_RESOURCE"),),
        brand_processes=(
            BrandProcessSpec(10, 1, 100, min_staff_required=2, max_staff_allowed=2),
            BrandProcessSpec(20, 1, 200, min_staff_required=1, max_staff_allowed=1),
        ),
        operating_days=op_days,
        employees=(
            EmployeeSpec(1, "E1", "Alice"),
            EmployeeSpec(2, "E2", "Bob"),
            EmployeeSpec(3, "E3", "Carol"),
        ),
        skills=(
            EmployeeSkillSpec(1, 10),
            EmployeeSkillSpec(2, 10),
            EmployeeSkillSpec(3, 20),
        ),
    )

    res = _engine().generate(data)
    assert res.is_complete is True
    nov_2 = [a for a in res.assignments if a.assignment_date == date(2026, 11, 2)]
    assert len(nov_2) == 3
    assert len({a.employee_id for a in nov_2}) == 3


def test_single_resource_blocks_second_employee_when_multi_process_disabled() -> None:
    """SINGLE_RESOURCE never assigns a 2nd distinct employee even if a 2nd process needs staff."""
    op_days = tuple(
        OperatingDaySpec(bp_id, dow, is_operating=(dow == 0))
        for bp_id in (10, 20)
        for dow in range(7)
    )
    data = SchedulingInput(
        year=2026,
        month=11,
        brands=(BrandSpec(1, "B1", "Single Brand", "SINGLE_RESOURCE"),),
        brand_processes=(
            BrandProcessSpec(10, 1, 100, min_staff_required=1, allow_multi_process_same_employee=False, priority=10),
            BrandProcessSpec(20, 1, 200, min_staff_required=1, allow_multi_process_same_employee=False, priority=20),
        ),
        operating_days=op_days,
        employees=(
            EmployeeSpec(1, "E1", "Alice"),
            EmployeeSpec(2, "E2", "Bob"),
        ),
        skills=(
            EmployeeSkillSpec(1, 10),
            EmployeeSkillSpec(2, 20),
        ),
    )

    res = _engine().generate(data)
    assert res.is_complete is False
    for d in (date(2026, 11, 2), date(2026, 11, 9)):
        day_emps = {a.employee_id for a in res.assignments if a.assignment_date == d}
        assert len(day_emps) == 1
    assert any(u.brand_process_id == 20 and u.assigned_staff == 0 for u in res.unfilled_requirements)


def test_open_reduced_holiday_applies_overrides_and_disables_target_top_up() -> None:
    """OPEN_REDUCED uses reduced_min_staff/reduced_max_staff and skips target_staff top-up."""
    data = SchedulingInput(
        year=2026,
        month=11,
        brands=(BrandSpec(1, "B1", "Brand 1", "MULTI_RESOURCE"),),
        brand_processes=(
            BrandProcessSpec(
                10, 1, 100, min_staff_required=2, target_staff=3, max_staff_allowed=3
            ),
        ),
        operating_days=tuple(
            OperatingDaySpec(10, dow, is_operating=(dow == 0)) for dow in range(7)
        ),
        public_holidays=frozenset({date(2026, 11, 2)}),
        brand_holiday_policies={
            (1, date(2026, 11, 2)): HolidayPolicySpec(
                date(2026, 11, 2), "OPEN_REDUCED", reduced_min_staff=1, reduced_max_staff=2
            )
        },
        employees=(
            EmployeeSpec(1, "E1", "Alice"),
            EmployeeSpec(2, "E2", "Bob"),
            EmployeeSpec(3, "E3", "Carol"),
        ),
        skills=(
            EmployeeSkillSpec(1, 10),
            EmployeeSkillSpec(2, 10),
            EmployeeSkillSpec(3, 10),
        ),
    )

    res = _engine().generate(data)
    assert res.is_complete is True
    # Nov 2 (OPEN_REDUCED): only 1 staff assigned (target_staff=3 disabled)
    nov_2 = [a for a in res.assignments if a.assignment_date == date(2026, 11, 2)]
    assert len(nov_2) == 1
    # Nov 9 (normal Monday): target_staff=3 reached
    nov_9 = [a for a in res.assignments if a.assignment_date == date(2026, 11, 9)]
    assert len(nov_9) == 3


def test_holiday_policy_precedence_and_partial_unfilled_counts() -> None:
    """Verify process override > brand default > CLOSED fallback, plus partial unfilled counts."""
    op_days = tuple(
        OperatingDaySpec(bp_id, dow, is_operating=(dow == 0))
        for bp_id in (10, 20, 30)
        for dow in range(7)
    )
    h_date = date(2026, 11, 2)
    data = SchedulingInput(
        year=2026,
        month=11,
        brands=(
            BrandSpec(1, "B1", "Brand 1", "MULTI_RESOURCE"),
            BrandSpec(2, "B2", "Brand 2", "SINGLE_RESOURCE"),
        ),
        brand_processes=(
            # bp 10: Brand 1 default OPEN_NORMAL, overridden by process CLOSED
            BrandProcessSpec(10, 1, 100, min_staff_required=1, max_staff_allowed=1),
            # bp 20: Brand 1 default OPEN_NORMAL (needs 3, only 1 available -> partial unfilled)
            BrandProcessSpec(20, 1, 200, min_staff_required=3, max_staff_allowed=3),
            # bp 30: Brand 2 has no policy -> CLOSED fallback
            BrandProcessSpec(30, 2, 100, min_staff_required=1, max_staff_allowed=1),
        ),
        operating_days=op_days,
        public_holidays=frozenset({h_date}),
        brand_holiday_policies={
            (1, h_date): HolidayPolicySpec(h_date, "OPEN_NORMAL"),
        },
        bp_holiday_policies={
            (10, h_date): HolidayPolicySpec(h_date, "CLOSED"),
        },
        employees=(EmployeeSpec(1, "E1", "Alice"),),
        skills=(
            EmployeeSkillSpec(1, 10),
            EmployeeSkillSpec(1, 20),
            EmployeeSkillSpec(1, 30),
        ),
    )

    res = _engine().generate(data)
    nov_2_assignments = [a for a in res.assignments if a.assignment_date == h_date]
    # Only bp 20 operated on Nov 2 (bp 10 closed by process override, bp 30 closed by fallback)
    assert len(nov_2_assignments) == 1
    assert nov_2_assignments[0].brand_process_id == 20

    nov_2_unfilled = [u for u in res.unfilled_requirements if u.conflict_date == h_date]
    assert len(nov_2_unfilled) == 1
    assert nov_2_unfilled[0].brand_process_id == 20
    assert nov_2_unfilled[0].required_min_staff == 3
    assert nov_2_unfilled[0].assigned_staff == 1

