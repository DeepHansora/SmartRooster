"""Deterministic pure-Python monthly roster scheduling engine."""

from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date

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


class SchedulingEngine:
    """Generates deterministic monthly rosters from normalized domain inputs."""

    def generate(self, data: SchedulingInput) -> SchedulingResult:
        """Generate a monthly roster for (data.year, data.month)."""
        _, days_in_month = calendar.monthrange(data.year, data.month)
        month_dates = [
            date(data.year, data.month, day) for day in range(1, days_in_month + 1)
        ]

        brands_by_id: dict[int, BrandSpec] = {
            b.brand_id: b for b in data.brands if b.is_active
        }
        active_bps: list[BrandProcessSpec] = sorted(
            [
                bp
                for bp in data.brand_processes
                if bp.is_active and bp.brand_id in brands_by_id
            ],
            key=lambda bp: (bp.priority, bp.brand_process_id),
        )
        op_days_map: dict[tuple[int, int], OperatingDaySpec] = {
            (od.brand_process_id, od.day_of_week): od for od in data.operating_days
        }

        active_employees: dict[int, EmployeeSpec] = {
            e.employee_id: e for e in data.employees if e.is_active
        }
        skills_by_bp: dict[int, dict[int, EmployeeSkillSpec]] = defaultdict(dict)
        for sk in data.skills:
            if sk.is_active and sk.employee_id in active_employees:
                skills_by_bp[sk.brand_process_id][sk.employee_id] = sk

        weekly_offs_by_emp: dict[int, list[WeeklyOffSpec]] = defaultdict(list)
        for wo in data.weekly_offs:
            weekly_offs_by_emp[wo.employee_id].append(wo)

        approved_leaves_by_emp: dict[int, list[LeaveSpec]] = defaultdict(list)
        for lv in data.leaves:
            if lv.status == "APPROVED":
                approved_leaves_by_emp[lv.employee_id].append(lv)

        prefs_by_emp: dict[int, EmployeePreferenceSpec] = {
            p.employee_id: p for p in data.preferences
        }

        consecutive_days: dict[int, int] = {
            emp_id: data.prior_consecutive_work_days.get(emp_id, 0)
            for emp_id in active_employees
        }
        total_days_worked: dict[int, int] = {emp_id: 0 for emp_id in active_employees}

        all_assignments: list[PlannedAssignment] = []
        unfilled: list[UnfilledRequirement] = []

        for current_date in month_dates:
            daily_reqs = self._build_daily_requirements(
                current_date=current_date,
                active_bps=active_bps,
                op_days_map=op_days_map,
                data=data,
            )
            if not daily_reqs:
                for emp_id in active_employees:
                    consecutive_days[emp_id] = 0
                continue

            available_emps = self._available_employees_on_date(
                current_date=current_date,
                active_employees=active_employees,
                weekly_offs_by_emp=weekly_offs_by_emp,
                approved_leaves_by_emp=approved_leaves_by_emp,
                consecutive_days=consecutive_days,
            )

            # Per-date tracking structures
            assigned_counts: dict[int, int] = {
                req.brand_process_id: 0 for req in daily_reqs
            }
            emp_brands_today: dict[int, set[int]] = defaultdict(set)
            emp_bps_today: dict[int, set[int]] = defaultdict(set)
            brand_emps_today: dict[int, set[int]] = defaultdict(set)
            bp_by_id = {bp.brand_process_id: bp for bp in active_bps}

            # Pass 1: Constrained-first allocation for mandatory minimum coverage
            remaining_min = {
                req.brand_process_id: req for req in daily_reqs if req.min_staff > 0
            }
            while remaining_min:
                candidates_by_bp: dict[int, list[int]] = {}
                for bp_id, req in remaining_min.items():
                    eligible = self._eligible_candidates(
                        req=req,
                        bp=bp_by_id[bp_id],
                        brand=brands_by_id[req.brand_id],
                        available_emps=available_emps,
                        skills_for_bp=skills_by_bp.get(bp_id, {}),
                        emp_brands_today=emp_brands_today,
                        emp_bps_today=emp_bps_today,
                        brand_emps_today=brand_emps_today,
                        assigned_count=assigned_counts[bp_id],
                    )
                    if eligible:
                        candidates_by_bp[bp_id] = eligible

                if not candidates_by_bp:
                    break

                # Pick most constrained slot first: fewest eligible candidates,
                # then process priority, then brand_process_id
                chosen_bp_id = min(
                    candidates_by_bp.keys(),
                    key=lambda bp_id: (
                        len(candidates_by_bp[bp_id]),
                        remaining_min[bp_id].priority,
                        bp_id,
                    ),
                )
                chosen_req = remaining_min[chosen_bp_id]
                chosen_emp_id = self._select_best_candidate(
                    eligible=candidates_by_bp[chosen_bp_id],
                    req=chosen_req,
                    current_date=current_date,
                    remaining_candidates_by_bp=candidates_by_bp,
                    skills_for_bp=skills_by_bp[chosen_bp_id],
                    prefs_by_emp=prefs_by_emp,
                    total_days_worked=total_days_worked,
                )

                self._record_assignment(
                    current_date=current_date,
                    emp_id=chosen_emp_id,
                    req=chosen_req,
                    all_assignments=all_assignments,
                    assigned_counts=assigned_counts,
                    emp_brands_today=emp_brands_today,
                    emp_bps_today=emp_bps_today,
                    brand_emps_today=brand_emps_today,
                    total_days_worked=total_days_worked,
                )

                if assigned_counts[chosen_bp_id] >= chosen_req.min_staff:
                    del remaining_min[chosen_bp_id]

            # Record any unfilled minimum coverage explicitly
            for bp_id in sorted(remaining_min.keys()):
                req = remaining_min[bp_id]
                got = assigned_counts[bp_id]
                unfilled.append(
                    UnfilledRequirement(
                        conflict_date=current_date,
                        brand_id=req.brand_id,
                        brand_process_id=req.brand_process_id,
                        required_min_staff=req.min_staff,
                        assigned_staff=got,
                        reason=(
                            f"Insufficient eligible employees on {current_date.isoformat()}: "
                            f"required {req.min_staff}, assigned {got}."
                        ),
                    )
                )

            # Pass 2: Optional target_staff top-up without violating max_staff or hard rules
            for req in sorted(daily_reqs, key=lambda r: (r.priority, r.brand_process_id)):
                if req.target_staff is None:
                    continue
                bp_id = req.brand_process_id
                while assigned_counts[bp_id] < req.target_staff:
                    eligible = self._eligible_candidates(
                        req=req,
                        bp=bp_by_id[bp_id],
                        brand=brands_by_id[req.brand_id],
                        available_emps=available_emps,
                        skills_for_bp=skills_by_bp.get(bp_id, {}),
                        emp_brands_today=emp_brands_today,
                        emp_bps_today=emp_bps_today,
                        brand_emps_today=brand_emps_today,
                        assigned_count=assigned_counts[bp_id],
                    )
                    if not eligible:
                        break
                    chosen_emp_id = self._select_best_candidate(
                        eligible=eligible,
                        req=req,
                        current_date=current_date,
                        remaining_candidates_by_bp={},
                        skills_for_bp=skills_by_bp[bp_id],
                        prefs_by_emp=prefs_by_emp,
                        total_days_worked=total_days_worked,
                    )
                    self._record_assignment(
                        current_date=current_date,
                        emp_id=chosen_emp_id,
                        req=req,
                        all_assignments=all_assignments,
                        assigned_counts=assigned_counts,
                        emp_brands_today=emp_brands_today,
                        emp_bps_today=emp_bps_today,
                        brand_emps_today=brand_emps_today,
                        total_days_worked=total_days_worked,
                    )

            # Update consecutive working-day streaks at end of day
            for emp_id in active_employees:
                if emp_bps_today.get(emp_id):
                    consecutive_days[emp_id] += 1
                else:
                    consecutive_days[emp_id] = 0

        all_assignments.sort(
            key=lambda a: (a.assignment_date, a.brand_process_id, a.employee_id)
        )
        return SchedulingResult(
            year=data.year,
            month=data.month,
            assignments=all_assignments,
            unfilled_requirements=unfilled,
        )

    def _build_daily_requirements(
        self,
        *,
        current_date: date,
        active_bps: list[BrandProcessSpec],
        op_days_map: dict[tuple[int, int], OperatingDaySpec],
        data: SchedulingInput,
    ) -> list[DailyCoverageRequirement]:
        dow = current_date.weekday()
        is_holiday = current_date in data.public_holidays
        reqs: list[DailyCoverageRequirement] = []

        for bp in active_bps:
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
                    brand_id=bp.brand_id,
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

            if max_staff is not None and target_staff is not None:
                target_staff = min(target_staff, max_staff)

            if min_staff == 0 and (target_staff is None or target_staff == 0):
                continue

            reqs.append(
                DailyCoverageRequirement(
                    assignment_date=current_date,
                    brand_id=bp.brand_id,
                    brand_process_id=bp.brand_process_id,
                    min_staff=min_staff,
                    target_staff=target_staff,
                    max_staff=max_staff,
                    priority=bp.priority,
                )
            )
        return reqs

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

    @staticmethod
    def _available_employees_on_date(
        *,
        current_date: date,
        active_employees: dict[int, EmployeeSpec],
        weekly_offs_by_emp: dict[int, list[WeeklyOffSpec]],
        approved_leaves_by_emp: dict[int, list[LeaveSpec]],
        consecutive_days: dict[int, int],
    ) -> dict[int, EmployeeSpec]:
        dow = current_date.weekday()
        available: dict[int, EmployeeSpec] = {}
        for emp_id, emp in active_employees.items():
            if consecutive_days[emp_id] >= emp.max_consecutive_work_days:
                continue
            on_weekly_off = any(
                wo.day_of_week == dow
                and wo.effective_from <= current_date
                and (wo.effective_to is None or current_date <= wo.effective_to)
                for wo in weekly_offs_by_emp.get(emp_id, ())
            )
            if on_weekly_off:
                continue
            on_leave = any(
                lv.start_date <= current_date <= lv.end_date
                for lv in approved_leaves_by_emp.get(emp_id, ())
            )
            if on_leave:
                continue
            available[emp_id] = emp
        return available

    @staticmethod
    def _eligible_candidates(
        *,
        req: DailyCoverageRequirement,
        bp: BrandProcessSpec,
        brand: BrandSpec,
        available_emps: dict[int, EmployeeSpec],
        skills_for_bp: dict[int, EmployeeSkillSpec],
        emp_brands_today: dict[int, set[int]],
        emp_bps_today: dict[int, set[int]],
        brand_emps_today: dict[int, set[int]],
        assigned_count: int,
    ) -> list[int]:
        if req.max_staff is not None and assigned_count >= req.max_staff:
            return []

        eligible: list[int] = []
        existing_brand_emps = brand_emps_today.get(brand.brand_id, set())

        for emp_id in skills_for_bp:
            emp = available_emps.get(emp_id)
            if emp is None:
                continue
            if bp.brand_process_id in emp_bps_today.get(emp_id, set()):
                continue

            # SINGLE_RESOURCE: at most 1 distinct employee per brand per day
            if brand.resource_mode == "SINGLE_RESOURCE":
                if existing_brand_emps and emp_id not in existing_brand_emps:
                    continue

            emp_brands = emp_brands_today.get(emp_id, set())
            if emp_brands:
                if brand.brand_id in emp_brands:
                    if not bp.allow_multi_process_same_employee:
                        continue
                else:
                    if not emp.allow_cross_brand_same_day:
                        continue

            eligible.append(emp_id)

        return eligible

    @staticmethod
    def _select_best_candidate(
        *,
        eligible: list[int],
        req: DailyCoverageRequirement,
        current_date: date,
        remaining_candidates_by_bp: dict[int, list[int]],
        skills_for_bp: dict[int, EmployeeSkillSpec],
        prefs_by_emp: dict[int, EmployeePreferenceSpec],
        total_days_worked: dict[int, int],
    ) -> int:
        dow = current_date.weekday()

        def _sort_key(emp_id: int) -> tuple[int, int, int, int, int, int, int]:
            # 1. Contention: fewer other unfilled slots needing this employee today
            contention = sum(
                1
                for other_bp_id, cands in remaining_candidates_by_bp.items()
                if other_bp_id != req.brand_process_id and emp_id in cands
            )
            # 2. Skill priority
            skill = skills_for_bp[emp_id]
            primary_rank = 0 if skill.is_primary else 1
            # 3. Soft preferences
            pref = prefs_by_emp.get(emp_id)
            pref_brand_rank = (
                0 if pref is not None and pref.preferred_brand_id == req.brand_id else 1
            )
            pref_off_rank = (
                1 if pref is not None and pref.preferred_off_day == dow else 0
            )
            # 4. Workload fairness & 5. deterministic employee ID
            return (
                contention,
                primary_rank,
                skill.skill_rank,
                pref_brand_rank,
                pref_off_rank,
                total_days_worked[emp_id],
                emp_id,
            )

        return min(eligible, key=_sort_key)

    @staticmethod
    def _record_assignment(
        *,
        current_date: date,
        emp_id: int,
        req: DailyCoverageRequirement,
        all_assignments: list[PlannedAssignment],
        assigned_counts: dict[int, int],
        emp_brands_today: dict[int, set[int]],
        emp_bps_today: dict[int, set[int]],
        brand_emps_today: dict[int, set[int]],
        total_days_worked: dict[int, int],
    ) -> None:
        first_assignment_today = len(emp_bps_today[emp_id]) == 0
        all_assignments.append(
            PlannedAssignment(
                assignment_date=current_date,
                employee_id=emp_id,
                brand_process_id=req.brand_process_id,
                brand_id=req.brand_id,
            )
        )
        assigned_counts[req.brand_process_id] += 1
        emp_brands_today[emp_id].add(req.brand_id)
        emp_bps_today[emp_id].add(req.brand_process_id)
        brand_emps_today[req.brand_id].add(emp_id)
        if first_assignment_today:
            total_days_worked[emp_id] += 1
