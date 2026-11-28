"""Independent pure-Python roster validation engine."""

from __future__ import annotations

import calendar
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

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

Severity = Literal["ERROR", "WARNING"]


@dataclass(frozen=True)
class ConflictItem:
    """Pure-Python conflict/gap record compatible with RosterConflict."""

    conflict_date: date
    brand_id: int | None
    brand_process_id: int | None
    employee_id: int | None
    conflict_type: str
    severity: Severity
    reason: str


@dataclass(frozen=True)
class ValidationResult:
    """Complete deterministic validation output for a monthly roster."""

    year: int
    month: int
    conflicts: list[ConflictItem]

    @property
    def has_blocking_conflicts(self) -> bool:
        return any(c.severity == "ERROR" for c in self.conflicts)

    @property
    def error_count(self) -> int:
        return sum(1 for c in self.conflicts if c.severity == "ERROR")

    @property
    def warning_count(self) -> int:
        return sum(1 for c in self.conflicts if c.severity == "WARNING")


class ValidationEngine:
    """Independently validates proposed roster assignments against all domain rules."""

    def validate(
        self,
        data: SchedulingInput,
        assignments: Sequence[PlannedAssignment],
    ) -> ValidationResult:
        _, days_in_month = calendar.monthrange(data.year, data.month)
        month_dates = [
            date(data.year, data.month, day) for day in range(1, days_in_month + 1)
        ]

        brands_by_id: dict[int, BrandSpec] = {b.brand_id: b for b in data.brands}
        bps_by_id: dict[int, BrandProcessSpec] = {
            bp.brand_process_id: bp for bp in data.brand_processes
        }
        op_days_map: dict[tuple[int, int], OperatingDaySpec] = {
            (od.brand_process_id, od.day_of_week): od for od in data.operating_days
        }
        emps_by_id: dict[int, EmployeeSpec] = {e.employee_id: e for e in data.employees}

        active_skills: set[tuple[int, int]] = {
            (sk.employee_id, sk.brand_process_id)
            for sk in data.skills
            if sk.is_active
        }
        weekly_offs_by_emp: dict[int, list[WeeklyOffSpec]] = defaultdict(list)
        for wo in data.weekly_offs:
            weekly_offs_by_emp[wo.employee_id].append(wo)

        leaves_by_emp: dict[int, list[LeaveSpec]] = defaultdict(list)
        for lv in data.leaves:
            leaves_by_emp[lv.employee_id].append(lv)

        prefs_by_emp: dict[int, EmployeePreferenceSpec] = {
            p.employee_id: p for p in data.preferences
        }

        conflicts: list[ConflictItem] = []

        # Group assignments by date
        assignments_by_date: dict[date, list[PlannedAssignment]] = defaultdict(list)
        for a in assignments:
            assignments_by_date[a.assignment_date].append(a)

        # 1. Per-assignment & per-day employee/brand/process checks
        consecutive_days: dict[int, int] = {
            emp_id: data.prior_consecutive_work_days.get(emp_id, 0)
            for emp_id in emps_by_id
        }

        for current_date in month_dates:
            day_assignments = assignments_by_date.get(current_date, [])
            is_holiday = current_date in data.public_holidays
            dow = current_date.weekday()

            emp_brands_today: dict[int, set[int]] = defaultdict(set)
            emp_bps_today: dict[int, list[int]] = defaultdict(list)
            brand_emps_today: dict[int, set[int]] = defaultdict(set)
            bp_assigned_counts: dict[int, int] = defaultdict(int)
            seen_emp_bp_today: set[tuple[int, int]] = set()

            for a in day_assignments:
                bp = bps_by_id.get(a.brand_process_id)
                brand = brands_by_id.get(bp.brand_id) if bp is not None else brands_by_id.get(a.brand_id)
                emp = emps_by_id.get(a.employee_id)
                resolved_brand_id = bp.brand_id if bp is not None else a.brand_id

                # Duplicate assignment guard
                if (a.employee_id, a.brand_process_id) in seen_emp_bp_today:
                    conflicts.append(
                        ConflictItem(
                            conflict_date=current_date,
                            brand_id=resolved_brand_id,
                            brand_process_id=a.brand_process_id,
                            employee_id=a.employee_id,
                            conflict_type="DUPLICATE_ASSIGNMENT",
                            severity="ERROR",
                            reason=f"Employee {a.employee_id} is assigned twice to brand_process {a.brand_process_id} on {current_date}.",
                        )
                    )
                    continue
                seen_emp_bp_today.add((a.employee_id, a.brand_process_id))
                bp_assigned_counts[a.brand_process_id] += 1

                # Skill / active qualification check
                if (
                    emp is None
                    or not emp.is_active
                    or (a.employee_id, a.brand_process_id) not in active_skills
                ):
                    conflicts.append(
                        ConflictItem(
                            conflict_date=current_date,
                            brand_id=resolved_brand_id,
                            brand_process_id=a.brand_process_id,
                            employee_id=a.employee_id,
                            conflict_type="UNQUALIFIED_EMPLOYEE",
                            severity="ERROR",
                            reason=f"Employee {a.employee_id} is inactive or not qualified for brand_process {a.brand_process_id}.",
                        )
                    )

                # Operating calendar & holiday check
                if bp is None or not bp.is_active or brand is None or not brand.is_active:
                    conflicts.append(
                        ConflictItem(
                            conflict_date=current_date,
                            brand_id=resolved_brand_id,
                            brand_process_id=a.brand_process_id,
                            employee_id=a.employee_id,
                            conflict_type="NON_OPERATING_DAY",
                            severity="ERROR",
                            reason=f"Brand-process {a.brand_process_id} or its brand is inactive.",
                        )
                    )
                else:
                    op_day = op_days_map.get((bp.brand_process_id, dow))
                    if op_day is not None and not op_day.is_operating:
                        conflicts.append(
                            ConflictItem(
                                conflict_date=current_date,
                                brand_id=brand.brand_id,
                                brand_process_id=bp.brand_process_id,
                                employee_id=a.employee_id,
                                conflict_type="NON_OPERATING_DAY",
                                severity="ERROR",
                                reason=f"Brand-process {bp.brand_process_id} does not operate on weekday {dow}.",
                            )
                        )
                    elif is_holiday:
                        policy = self._resolve_holiday_policy(
                            bp_id=bp.brand_process_id,
                            brand_id=brand.brand_id,
                            current_date=current_date,
                            data=data,
                        )
                        if policy.policy_type == "CLOSED":
                            conflicts.append(
                                ConflictItem(
                                    conflict_date=current_date,
                                    brand_id=brand.brand_id,
                                    brand_process_id=bp.brand_process_id,
                                    employee_id=a.employee_id,
                                    conflict_type="HOLIDAY_CONFLICT",
                                    severity="ERROR",
                                    reason=f"Brand-process {bp.brand_process_id} is CLOSED on public holiday {current_date}.",
                                )
                            )

                emp_brands_today[a.employee_id].add(resolved_brand_id)
                emp_bps_today[a.employee_id].append(a.brand_process_id)
                brand_emps_today[resolved_brand_id].add(a.employee_id)

            # Employee-level daily checks (once per employee per date)
            for emp_id in sorted(emp_bps_today.keys()):
                emp = emps_by_id.get(emp_id)

                # Approved & pending leaves
                emp_leaves = leaves_by_emp.get(emp_id, [])
                if any(
                    lv.status == "APPROVED" and lv.start_date <= current_date <= lv.end_date
                    for lv in emp_leaves
                ):
                    conflicts.append(
                        ConflictItem(
                            conflict_date=current_date,
                            brand_id=None,
                            brand_process_id=None,
                            employee_id=emp_id,
                            conflict_type="LEAVE_CONFLICT",
                            severity="ERROR",
                            reason=f"Employee {emp_id} is assigned while on APPROVED leave on {current_date}.",
                        )
                    )
                elif any(
                    lv.status == "PENDING" and lv.start_date <= current_date <= lv.end_date
                    for lv in emp_leaves
                ):
                    conflicts.append(
                        ConflictItem(
                            conflict_date=current_date,
                            brand_id=None,
                            brand_process_id=None,
                            employee_id=emp_id,
                            conflict_type="PENDING_LEAVE_NOTICE",
                            severity="WARNING",
                            reason=f"Employee {emp_id} has a PENDING leave request on {current_date}.",
                        )
                    )

                # Effective weekly off check
                if any(
                    wo.day_of_week == dow
                    and wo.effective_from <= current_date
                    and (wo.effective_to is None or current_date <= wo.effective_to)
                    for wo in weekly_offs_by_emp.get(emp_id, [])
                ):
                    conflicts.append(
                        ConflictItem(
                            conflict_date=current_date,
                            brand_id=None,
                            brand_process_id=None,
                            employee_id=emp_id,
                            conflict_type="WEEKLY_OFF_CONFLICT",
                            severity="ERROR",
                            reason=f"Employee {emp_id} is scheduled on mandatory weekly off ({current_date}).",
                        )
                    )

                # Cross-brand double booking check
                if (
                    len(emp_brands_today[emp_id]) > 1
                    and emp is not None
                    and not emp.allow_cross_brand_same_day
                ):
                    conflicts.append(
                        ConflictItem(
                            conflict_date=current_date,
                            brand_id=None,
                            brand_process_id=None,
                            employee_id=emp_id,
                            conflict_type="CROSS_BRAND_DOUBLE_BOOKING",
                            severity="ERROR",
                            reason=f"Employee {emp_id} is assigned to multiple brands on {current_date} without cross-brand permission.",
                        )
                    )

                # Multi-process same-brand check
                bps_by_brand_for_emp: dict[int, list[int]] = defaultdict(list)
                for bp_id in emp_bps_today[emp_id]:
                    bp_obj = bps_by_id.get(bp_id)
                    if bp_obj is not None:
                        bps_by_brand_for_emp[bp_obj.brand_id].append(bp_id)
                for b_id, bp_ids in bps_by_brand_for_emp.items():
                    if len(bp_ids) > 1:
                        disallowed = [
                            bp_id
                            for bp_id in bp_ids
                            if not bps_by_id[bp_id].allow_multi_process_same_employee
                        ]
                        if disallowed:
                            conflicts.append(
                                ConflictItem(
                                    conflict_date=current_date,
                                    brand_id=b_id,
                                    brand_process_id=disallowed[0],
                                    employee_id=emp_id,
                                    conflict_type="MULTI_PROCESS_VIOLATION",
                                    severity="ERROR",
                                    reason=f"Employee {emp_id} assigned to multiple processes on brand {b_id} when multi-process is disabled.",
                                )
                            )

                # Soft preference warning (preferred off day)
                pref = prefs_by_emp.get(emp_id)
                if pref is not None and pref.preferred_off_day == dow:
                    conflicts.append(
                        ConflictItem(
                            conflict_date=current_date,
                            brand_id=None,
                            brand_process_id=None,
                            employee_id=emp_id,
                            conflict_type="SOFT_PREFERENCE_MISMATCH",
                            severity="WARNING",
                            reason=f"Employee {emp_id} assigned on preferred off day (weekday {dow}).",
                        )
                    )

                # Consecutive working days check
                if emp is not None:
                    consecutive_days[emp_id] = consecutive_days.get(emp_id, 0) + 1
                    if consecutive_days[emp_id] > emp.max_consecutive_work_days:
                        conflicts.append(
                            ConflictItem(
                                conflict_date=current_date,
                                brand_id=None,
                                brand_process_id=None,
                                employee_id=emp_id,
                                conflict_type="MAX_CONSECUTIVE_DAYS",
                                severity="ERROR",
                                reason=(
                                    f"Employee {emp_id} reached {consecutive_days[emp_id]} consecutive "
                                    f"work days (limit {emp.max_consecutive_work_days})."
                                ),
                            )
                        )

            # Reset consecutive streak for employees who did not work today
            worked_today = set(emp_bps_today.keys())
            for emp_id in emps_by_id:
                if emp_id not in worked_today:
                    consecutive_days[emp_id] = 0

            # SINGLE_RESOURCE brand check (at most 1 distinct employee per brand/day)
            for brand_id, emp_ids in brand_emps_today.items():
                brand = brands_by_id.get(brand_id)
                if (
                    brand is not None
                    and brand.resource_mode == "SINGLE_RESOURCE"
                    and len(emp_ids) > 1
                ):
                    conflicts.append(
                        ConflictItem(
                            conflict_date=current_date,
                            brand_id=brand_id,
                            brand_process_id=None,
                            employee_id=None,
                            conflict_type="SINGLE_RESOURCE_VIOLATION",
                            severity="ERROR",
                            reason=f"SINGLE_RESOURCE brand {brand_id} has {len(emp_ids)} distinct employees on {current_date} (max 1).",
                        )
                    )

            # 2. Coverage checks for all active operating brand-processes
            for bp in bps_by_id.values():
                brand = brands_by_id.get(bp.brand_id)
                if not bp.is_active or brand is None or not brand.is_active:
                    continue

                op_day = op_days_map.get((bp.brand_process_id, dow))
                if op_day is not None and not op_day.is_operating:
                    continue

                min_staff = (
                    op_day.min_staff_override
                    if op_day is not None and op_day.min_staff_override is not None
                    else bp.min_staff_required
                )
                max_staff = (
                    op_day.max_staff_override
                    if op_day is not None and op_day.max_staff_override is not None
                    else bp.max_staff_allowed
                )
                target_staff = bp.target_staff

                if is_holiday:
                    policy = self._resolve_holiday_policy(
                        bp_id=bp.brand_process_id,
                        brand_id=brand.brand_id,
                        current_date=current_date,
                        data=data,
                    )
                    if policy.policy_type == "CLOSED":
                        continue
                    if policy.policy_type == "OPEN_REDUCED":
                        if policy.reduced_min_staff is not None:
                            min_staff = policy.reduced_min_staff
                        if policy.reduced_max_staff is not None:
                            max_staff = policy.reduced_max_staff
                        target_staff = None

                assigned = bp_assigned_counts.get(bp.brand_process_id, 0)
                if assigned < min_staff:
                    conflicts.append(
                        ConflictItem(
                            conflict_date=current_date,
                            brand_id=brand.brand_id,
                            brand_process_id=bp.brand_process_id,
                            employee_id=None,
                            conflict_type="UNDER_COVERAGE",
                            severity="ERROR",
                            reason=(
                                f"Under-coverage on {current_date} for brand_process {bp.brand_process_id}: "
                                f"required {min_staff}, assigned {assigned}."
                            ),
                        )
                    )
                elif max_staff is not None and assigned > max_staff:
                    conflicts.append(
                        ConflictItem(
                            conflict_date=current_date,
                            brand_id=brand.brand_id,
                            brand_process_id=bp.brand_process_id,
                            employee_id=None,
                            conflict_type="OVER_COVERAGE",
                            severity="ERROR",
                            reason=(
                                f"Over-coverage on {current_date} for brand_process {bp.brand_process_id}: "
                                f"max {max_staff}, assigned {assigned}."
                            ),
                        )
                    )
                elif target_staff is not None:
                    eff_target = (
                        min(target_staff, max_staff)
                        if max_staff is not None
                        else target_staff
                    )
                    if assigned < eff_target:
                        conflicts.append(
                            ConflictItem(
                                conflict_date=current_date,
                                brand_id=brand.brand_id,
                                brand_process_id=bp.brand_process_id,
                                employee_id=None,
                                conflict_type="BELOW_TARGET_STAFF",
                                severity="WARNING",
                                reason=(
                                    f"Below target staffing on {current_date} for brand_process {bp.brand_process_id}: "
                                    f"target {eff_target}, assigned {assigned}."
                                ),
                            )
                        )

        conflicts.sort(
            key=lambda c: (
                c.conflict_date,
                0 if c.severity == "ERROR" else 1,
                c.conflict_type,
                c.brand_id or 0,
                c.brand_process_id or 0,
                c.employee_id or 0,
            )
        )
        return ValidationResult(year=data.year, month=data.month, conflicts=conflicts)

    @staticmethod
    def _resolve_holiday_policy(
        *,
        bp_id: int,
        brand_id: int,
        current_date: date,
        data: SchedulingInput,
    ) -> HolidayPolicySpec:
        bp_pol = data.bp_holiday_policies.get((bp_id, current_date))
        if bp_pol is not None:
            return bp_pol
        brand_pol = data.brand_holiday_policies.get((brand_id, current_date))
        if brand_pol is not None:
            return brand_pol
        return HolidayPolicySpec(
            holiday_date=current_date, policy_type=data.default_holiday_policy
        )
