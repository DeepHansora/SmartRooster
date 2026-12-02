"""Service layer for monthly roster generation, validation, and retrieval."""

from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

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
    PlannedAssignment,
    SchedulingInput,
    WeeklyOffSpec,
)
from app.engine.validator import ValidationEngine
from app.models.employee import Employee
from app.models.organization import BrandProcess
from app.models.roster import Roster, RosterAssignment, RosterConflict
from app.repositories.roster import RosterRepository
from app.schemas.roster import (
    RosterAssignmentCreate,
    RosterAssignmentReplace,
    RosterGenerateRequest,
    RosterPublishRequest,
    RosterRepairResponse,
)
from app.services.exceptions import BusinessRuleError, ConflictError, NotFoundError


class RosterService:
    """Orchestrates loading DB state, scheduling, validating, and persisting rosters."""

    def __init__(
        self,
        db: Session,
        *,
        scheduler: SchedulingEngine | None = None,
        validator: ValidationEngine | None = None,
    ) -> None:
        self.db = db
        self.repo = RosterRepository(db)
        self.scheduler = scheduler or SchedulingEngine()
        self.validator = validator or ValidationEngine()

    def generate_monthly_roster(self, data: RosterGenerateRequest) -> Roster:
        latest = self.repo.get_latest_roster_for_period(data.year, data.month)
        if latest is not None and not data.regenerate:
            raise ConflictError(
                f"Roster for {data.year}-{data.month:02d} already exists "
                f"(version {latest.version}, status {latest.status}). "
                "Set regenerate=true to create a new draft version."
            )

        scheduling_input = self._build_scheduling_input(data.year, data.month)
        if not scheduling_input.brand_processes:
            raise BusinessRuleError(
                "Cannot generate roster: no active brand-processes are configured."
            )

        # 1. Deterministic generation
        scheduling_result = self.scheduler.generate(scheduling_input)
        # 2. Independent validation
        validation_result = self.validator.validate(
            scheduling_input, scheduling_result.assignments
        )

        # Determine version & parent lineage
        if latest is None:
            new_version = 1
            parent_roster_id = None
        else:
            new_version = latest.version + 1
            published = self.repo.get_published_roster_for_period(data.year, data.month)
            parent_roster_id = published.id if published is not None else latest.id

        try:
            roster = Roster(
                year=data.year,
                month=data.month,
                version=new_version,
                status="DRAFT",
                parent_roster_id=parent_roster_id,
                has_blocking_conflicts=validation_result.has_blocking_conflicts,
                generated_by=data.generated_by,
                notes=data.notes,
            )
            self.db.add(roster)
            self.db.flush()

            for a in scheduling_result.assignments:
                self.db.add(
                    RosterAssignment(
                        roster_id=roster.id,
                        assignment_date=a.assignment_date,
                        employee_id=a.employee_id,
                        brand_process_id=a.brand_process_id,
                        assignment_source="AUTO",
                    )
                )

            for c in validation_result.conflicts:
                self.db.add(
                    RosterConflict(
                        roster_id=roster.id,
                        conflict_date=c.conflict_date,
                        brand_id=c.brand_id,
                        brand_process_id=c.brand_process_id,
                        employee_id=c.employee_id,
                        conflict_type=c.conflict_type,
                        severity=c.severity,
                        reason=c.reason,
                    )
                )

            self.db.commit()
            self.db.refresh(roster)
            return roster
        except Exception:
            self.db.rollback()
            raise

    def list_rosters(
        self,
        *,
        year: int | None = None,
        month: int | None = None,
        status: str | None = None,
    ) -> list[Roster]:
        return self.repo.list_rosters(year=year, month=month, status=status)

    def list_rosters_for_period(self, year: int, month: int) -> list[Roster]:
        return self.repo.list_rosters_for_period(year, month)

    def list_rosters_paginated(
        self,
        *,
        year: int | None = None,
        month: int | None = None,
        status: str | None = None,
        page: int,
        page_size: int,
    ) -> tuple[list[Roster], int]:
        return self.repo.list_rosters_paginated(
            year=year, month=month, status=status, page=page, page_size=page_size
        )

    def get_roster(self, roster_id: int) -> Roster:
        roster = self.repo.get_roster(roster_id)
        if roster is None:
            raise NotFoundError(f"Roster {roster_id} not found.")
        return roster

    def get_roster_detail_counts(self, roster_id: int) -> tuple[int, int, int]:
        return self.repo.get_roster_detail_counts(roster_id)

    def list_assignments(
        self,
        roster_id: int,
        *,
        pod_id: int | None = None,
        brand_id: int | None = None,
        brand_process_id: int | None = None,
        employee_id: int | None = None,
    ) -> list[RosterAssignment]:
        self.get_roster(roster_id)
        return self.repo.list_assignments(
            roster_id,
            pod_id=pod_id,
            brand_id=brand_id,
            brand_process_id=brand_process_id,
            employee_id=employee_id,
        )

    def list_assignments_paginated(
        self,
        roster_id: int,
        *,
        pod_id: int | None = None,
        brand_id: int | None = None,
        brand_process_id: int | None = None,
        employee_id: int | None = None,
        page: int,
        page_size: int,
    ) -> tuple[list[RosterAssignment], int]:
        self.get_roster(roster_id)
        return self.repo.list_assignments_paginated(
            roster_id,
            pod_id=pod_id,
            brand_id=brand_id,
            brand_process_id=brand_process_id,
            employee_id=employee_id,
            page=page,
            page_size=page_size,
        )

    def list_conflicts(
        self, roster_id: int, *, severity: str | None = None
    ) -> list[RosterConflict]:
        self.get_roster(roster_id)
        return self.repo.list_conflicts(roster_id, severity=severity)

    def list_conflicts_paginated(
        self,
        roster_id: int,
        *,
        severity: str | None = None,
        page: int,
        page_size: int,
    ) -> tuple[list[RosterConflict], int]:
        self.get_roster(roster_id)
        return self.repo.list_conflicts_paginated(
            roster_id, severity=severity, page=page, page_size=page_size
        )

    # --- Manual Draft Editing & Revalidation ---
    def add_assignment(
        self, roster_id: int, data: RosterAssignmentCreate
    ) -> RosterAssignment:
        roster = self._ensure_editable_draft(roster_id)
        self._validate_assignment_target(
            roster, data.assignment_date, data.employee_id, data.brand_process_id
        )
        if (
            self.repo.get_assignment_by_key(
                roster.id, data.employee_id, data.assignment_date, data.brand_process_id
            )
            is not None
        ):
            raise ConflictError(
                f"Employee {data.employee_id} is already assigned to brand_process "
                f"{data.brand_process_id} on {data.assignment_date}."
            )

        try:
            assignment = RosterAssignment(
                roster_id=roster.id,
                assignment_date=data.assignment_date,
                employee_id=data.employee_id,
                brand_process_id=data.brand_process_id,
                assignment_source="MANUAL",
                notes=data.notes,
            )
            self.db.add(assignment)
            self.db.flush()
            self._revalidate_and_persist(roster)
            self.db.commit()
            self.db.refresh(assignment)
            return assignment
        except Exception:
            self.db.rollback()
            raise

    def replace_assignment_employee(
        self, roster_id: int, assignment_id: int, data: RosterAssignmentReplace
    ) -> RosterAssignment:
        roster = self._ensure_editable_draft(roster_id)
        assignment = self.repo.get_assignment(assignment_id)
        if assignment is None or assignment.roster_id != roster_id:
            raise NotFoundError(
                f"Assignment {assignment_id} not found in roster {roster_id}."
            )

        self._validate_assignment_target(
            roster, assignment.assignment_date, data.employee_id, assignment.brand_process_id
        )
        if data.employee_id != assignment.employee_id:
            existing = self.repo.get_assignment_by_key(
                roster.id,
                data.employee_id,
                assignment.assignment_date,
                assignment.brand_process_id,
            )
            if existing is not None:
                raise ConflictError(
                    f"Employee {data.employee_id} is already assigned to brand_process "
                    f"{assignment.brand_process_id} on {assignment.assignment_date}."
                )

        try:
            assignment.employee_id = data.employee_id
            assignment.assignment_source = "MANUAL"
            if data.notes is not None:
                assignment.notes = data.notes
            self.db.flush()
            self._revalidate_and_persist(roster)
            self.db.commit()
            self.db.refresh(assignment)
            return assignment
        except Exception:
            self.db.rollback()
            raise

    def remove_assignment(self, roster_id: int, assignment_id: int) -> None:
        roster = self._ensure_editable_draft(roster_id)
        assignment = self.repo.get_assignment(assignment_id)
        if assignment is None or assignment.roster_id != roster_id:
            raise NotFoundError(
                f"Assignment {assignment_id} not found in roster {roster_id}."
            )

        try:
            self.db.delete(assignment)
            self.db.flush()
            self._revalidate_and_persist(roster)
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

    # --- Publishing & Approval ---
    def publish_roster(
        self, roster_id: int, data: RosterPublishRequest | None = None
    ) -> Roster:
        payload = data or RosterPublishRequest()
        try:
            roster = self.repo.get_roster_for_update(roster_id)
            if roster is None:
                raise NotFoundError(f"Roster {roster_id} not found.")
            if roster.status != "DRAFT":
                raise ConflictError(
                    f"Roster {roster_id} has status '{roster.status}' and cannot be published. "
                    "Only DRAFT rosters can be published."
                )

            # Independently revalidate and persist latest conflict state before publish gate
            self._revalidate_and_persist(roster)
            self.db.flush()
            _, error_count, warning_count = self.repo.get_roster_detail_counts(roster.id)
            if error_count > 0:
                self.db.commit()
                raise ConflictError(
                    f"Cannot publish roster {roster_id}: {error_count} blocking ERROR "
                    f"conflict(s) and {warning_count} WARNING(s) exist."
                )

            prev_published = self.repo.get_published_roster_for_period_for_update(
                roster.year, roster.month
            )
            if prev_published is not None and prev_published.id != roster.id:
                prev_published.status = "ARCHIVED"
                self.db.flush()

            roster.status = "PUBLISHED"
            roster.published_by = payload.published_by
            roster.published_at = datetime.now(timezone.utc)
            self.db.commit()
            self.db.refresh(roster)
            return roster
        except (NotFoundError, ConflictError):
            raise
        except IntegrityError as exc:
            self.db.rollback()
            raise ConflictError(
                f"Cannot publish roster {roster_id} due to a concurrent publish conflict."
            ) from exc
        except Exception:
            self.db.rollback()
            raise

    # --- Safe Draft Auto-Repair ---
    def repair_draft_roster(self, roster_id: int) -> RosterRepairResponse:
        """Resolve avoidable UNDER_COVERAGE conflicts on a DRAFT without violating hard rules."""
        roster = self._ensure_editable_draft(roster_id)
        scheduling_input = self._build_scheduling_input(roster.year, roster.month)
        current_assignments = self.repo.list_assignments(roster.id)

        bp_by_id = {bp.brand_process_id: bp for bp in scheduling_input.brand_processes}
        brand_by_id = {b.brand_id: b for b in scheduling_input.brands}
        emp_by_id = {e.employee_id: e for e in scheduling_input.employees}

        active_skills: set[tuple[int, int]] = {
            (sk.employee_id, sk.brand_process_id)
            for sk in scheduling_input.skills
            if sk.is_active
        }
        approved_leaves_by_emp: dict[int, list[LeaveSpec]] = defaultdict(list)
        for lv in scheduling_input.leaves:
            if lv.status == "APPROVED":
                approved_leaves_by_emp[lv.employee_id].append(lv)

        weekly_offs_by_emp: dict[int, list[WeeklyOffSpec]] = defaultdict(list)
        for wo in scheduling_input.weekly_offs:
            weekly_offs_by_emp[wo.employee_id].append(wo)

        def _planned_from_orm(rows: list[RosterAssignment]) -> list[PlannedAssignment]:
            result: list[PlannedAssignment] = []
            for a in rows:
                bp = bp_by_id.get(a.brand_process_id)
                b_id = bp.brand_id if bp is not None else 0
                result.append(
                    PlannedAssignment(
                        assignment_date=a.assignment_date,
                        employee_id=a.employee_id,
                        brand_process_id=a.brand_process_id,
                        brand_id=b_id,
                    )
                )
            return result

        before_val = self.validator.validate(
            scheduling_input, _planned_from_orm(current_assignments)
        )
        before_errors = before_val.error_count
        before_warnings = before_val.warning_count

        under_cov = [
            c
            for c in before_val.conflicts
            if c.conflict_type == "UNDER_COVERAGE" and c.brand_process_id is not None
        ]
        if not under_cov:
            return RosterRepairResponse(
                roster_id=roster.id,
                before_errors=before_errors,
                after_errors=before_errors,
                before_warnings=before_warnings,
                after_warnings=before_warnings,
                repairs_applied=0,
                has_blocking_conflicts=roster.has_blocking_conflicts,
            )

        # Index existing assignments by date
        by_date: dict[date, list[RosterAssignment]] = defaultdict(list)
        for a in current_assignments:
            by_date[a.assignment_date].append(a)

        _, days_in_month = calendar.monthrange(roster.year, roster.month)
        month_dates = [date(roster.year, roster.month, d) for d in range(1, days_in_month + 1)]

        def _is_emp_available_on_date(emp_id: int, d: date) -> bool:
            emp = emp_by_id.get(emp_id)
            if emp is None or not emp.is_active:
                return False
            dow = d.weekday()
            if any(
                wo.day_of_week == dow
                and wo.effective_from <= d
                and (wo.effective_to is None or d <= wo.effective_to)
                for wo in weekly_offs_by_emp.get(emp_id, ())
            ):
                return False
            if any(lv.start_date <= d <= lv.end_date for lv in approved_leaves_by_emp.get(emp_id, ())):
                return False
            return True

        def _would_exceed_consecutive(emp_id: int, target_date: date) -> bool:
            emp = emp_by_id.get(emp_id)
            if emp is None:
                return True
            streak = scheduling_input.prior_consecutive_work_days.get(emp_id, 0)
            for d in month_dates:
                worked = d == target_date or any(a.employee_id == emp_id for a in by_date.get(d, ()))
                if worked:
                    streak += 1
                    if streak > emp.max_consecutive_work_days:
                        return True
                else:
                    streak = 0
            return False

        def _can_assign_to_bp(emp_id: int, bp_id: int, d: date) -> bool:
            if (emp_id, bp_id) not in active_skills:
                return False
            if not _is_emp_available_on_date(emp_id, d):
                return False
            bp = bp_by_id.get(bp_id)
            brand = brand_by_id.get(bp.brand_id) if bp is not None else None
            if bp is None or brand is None:
                return False
            day_rows = by_date.get(d, [])
            if any(a.employee_id == emp_id and a.brand_process_id == bp_id for a in day_rows):
                return False
            if brand.resource_mode == "SINGLE_RESOURCE":
                brand_emps = {
                    a.employee_id
                    for a in day_rows
                    if bp_by_id.get(a.brand_process_id) is not None
                    and bp_by_id[a.brand_process_id].brand_id == brand.brand_id
                }
                if brand_emps and emp_id not in brand_emps:
                    return False
            emp_brands = {
                bp_by_id[a.brand_process_id].brand_id
                for a in day_rows
                if a.employee_id == emp_id and a.brand_process_id in bp_by_id
            }
            if emp_brands:
                if brand.brand_id in emp_brands:
                    if not bp.allow_multi_process_same_employee:
                        return False
                elif not emp_by_id[emp_id].allow_cross_brand_same_day:
                    return False
            else:
                if _would_exceed_consecutive(emp_id, d):
                    return False
            return True

        repairs_applied = 0
        try:
            for conflict in under_cov:
                d = conflict.conflict_date
                bp_id = conflict.brand_process_id
                if bp_id is None or bp_id not in bp_by_id:
                    continue
                bp = bp_by_id[bp_id]
                brand = brand_by_id.get(bp.brand_id)
                if brand is None:
                    continue

                # Pass A: Direct eligible addition
                added = False
                for emp_id in sorted(emp_by_id.keys()):
                    if _can_assign_to_bp(emp_id, bp_id, d):
                        new_row = RosterAssignment(
                            roster_id=roster.id,
                            assignment_date=d,
                            employee_id=emp_id,
                            brand_process_id=bp_id,
                            assignment_source="MANUAL",
                            notes="Auto-repaired coverage",
                        )
                        self.db.add(new_row)
                        by_date[d].append(new_row)
                        repairs_applied += 1
                        added = True
                        break
                if added:
                    continue

                # Pass B: SINGLE_RESOURCE multi-process swap
                if brand.resource_mode == "SINGLE_RESOURCE" and bp.allow_multi_process_same_employee:
                    day_rows = by_date.get(d, [])
                    brand_rows = [
                        a
                        for a in day_rows
                        if a.brand_process_id in bp_by_id
                        and bp_by_id[a.brand_process_id].brand_id == brand.brand_id
                    ]
                    if brand_rows and all(
                        bp_by_id[a.brand_process_id].allow_multi_process_same_employee
                        for a in brand_rows
                    ):
                        needed_bps = {a.brand_process_id for a in brand_rows} | {bp_id}
                        for cand_id in sorted(emp_by_id.keys()):
                            if not all((cand_id, req_bp) in active_skills for req_bp in needed_bps):
                                continue
                            if not _is_emp_available_on_date(cand_id, d):
                                continue
                            cand_other_brands = {
                                bp_by_id[a.brand_process_id].brand_id
                                for a in day_rows
                                if a.employee_id == cand_id
                                and a.brand_process_id in bp_by_id
                                and bp_by_id[a.brand_process_id].brand_id != brand.brand_id
                            }
                            if cand_other_brands and not emp_by_id[cand_id].allow_cross_brand_same_day:
                                continue
                            if not cand_other_brands and _would_exceed_consecutive(cand_id, d):
                                continue

                            # Swap existing brand_rows to cand_id and add cand_id to bp_id
                            for row in brand_rows:
                                row.employee_id = cand_id
                                row.assignment_source = "MANUAL"
                                row.notes = "Auto-repaired multi-process swap"
                            new_row = RosterAssignment(
                                roster_id=roster.id,
                                assignment_date=d,
                                employee_id=cand_id,
                                brand_process_id=bp_id,
                                assignment_source="MANUAL",
                                notes="Auto-repaired multi-process coverage",
                            )
                            self.db.add(new_row)
                            by_date[d].append(new_row)
                            repairs_applied += 1
                            break

            self.db.flush()
            self._revalidate_and_persist(roster)
            self.db.commit()
            self.db.refresh(roster)
            _, after_errors, after_warnings = self.repo.get_roster_detail_counts(roster.id)
            return RosterRepairResponse(
                roster_id=roster.id,
                before_errors=before_errors,
                after_errors=after_errors,
                before_warnings=before_warnings,
                after_warnings=after_warnings,
                repairs_applied=repairs_applied,
                has_blocking_conflicts=roster.has_blocking_conflicts,
            )
        except Exception:
            self.db.rollback()
            raise
    def _ensure_editable_draft(self, roster_id: int) -> Roster:
        roster = self.get_roster(roster_id)
        if roster.status != "DRAFT":
            raise ConflictError(
                f"Roster {roster_id} has status '{roster.status}' and cannot be edited directly. "
                "Only DRAFT rosters can be modified."
            )
        return roster

    def _validate_assignment_target(
        self,
        roster: Roster,
        assignment_date: date,
        employee_id: int,
        brand_process_id: int,
    ) -> None:
        if assignment_date.year != roster.year or assignment_date.month != roster.month:
            raise BusinessRuleError(
                f"assignment_date {assignment_date} is outside roster period "
                f"{roster.year}-{roster.month:02d}."
            )
        if self.db.get(Employee, employee_id) is None:
            raise NotFoundError(f"Employee {employee_id} not found.")
        if self.db.get(BrandProcess, brand_process_id) is None:
            raise NotFoundError(f"BrandProcess {brand_process_id} not found.")

    def _revalidate_and_persist(self, roster: Roster) -> None:
        scheduling_input = self._build_scheduling_input(roster.year, roster.month)
        bp_brand_map = {bp.brand_process_id: bp.brand_id for bp in scheduling_input.brand_processes}
        current_assignments = self.repo.list_assignments(roster.id)

        planned: list[PlannedAssignment] = []
        for a in current_assignments:
            brand_id = bp_brand_map.get(a.brand_process_id)
            if brand_id is None:
                bp = self.db.get(BrandProcess, a.brand_process_id)
                brand_id = bp.brand_id if bp is not None else 0
            planned.append(
                PlannedAssignment(
                    assignment_date=a.assignment_date,
                    employee_id=a.employee_id,
                    brand_process_id=a.brand_process_id,
                    brand_id=brand_id,
                )
            )

        validation_result = self.validator.validate(scheduling_input, planned)
        self.repo.delete_conflicts_for_roster(roster.id)
        for c in validation_result.conflicts:
            self.db.add(
                RosterConflict(
                    roster_id=roster.id,
                    conflict_date=c.conflict_date,
                    brand_id=c.brand_id,
                    brand_process_id=c.brand_process_id,
                    employee_id=c.employee_id,
                    conflict_type=c.conflict_type,
                    severity=c.severity,
                    reason=c.reason,
                )
            )
        roster.has_blocking_conflicts = validation_result.has_blocking_conflicts

    def _build_scheduling_input(self, year: int, month: int) -> SchedulingInput:
        _, days_in_month = calendar.monthrange(year, month)
        month_start = date(year, month, 1)
        month_end = date(year, month, days_in_month)

        brands = self.repo.load_active_brands()
        active_brand_ids = {b.id for b in brands}
        brand_specs = tuple(
            BrandSpec(
                brand_id=b.id,
                code=b.code,
                name=b.name,
                resource_mode=b.resource_mode,  # type: ignore[arg-type]
                is_active=b.is_active,
            )
            for b in brands
        )

        brand_processes = [
            bp
            for bp in self.repo.load_active_brand_processes()
            if bp.brand_id in active_brand_ids
        ]
        active_bp_ids = {bp.id for bp in brand_processes}
        bp_specs = tuple(
            BrandProcessSpec(
                brand_process_id=bp.id,
                brand_id=bp.brand_id,
                process_id=bp.process_id,
                min_staff_required=bp.min_staff_required,
                target_staff=bp.target_staff,
                max_staff_allowed=bp.max_staff_allowed,
                allow_multi_process_same_employee=bp.allow_multi_process_same_employee,
                priority=bp.priority,
                is_active=bp.is_active,
            )
            for bp in brand_processes
        )

        op_day_specs = tuple(
            OperatingDaySpec(
                brand_process_id=od.brand_process_id,
                day_of_week=od.day_of_week,
                is_operating=od.is_operating,
                min_staff_override=od.min_staff_override,
                max_staff_override=od.max_staff_override,
            )
            for od in self.repo.load_operating_days()
            if od.brand_process_id in active_bp_ids
        )

        holidays = self.repo.load_holidays_in_range(month_start, month_end)
        holiday_date_by_id = {h.id: h.holiday_date for h in holidays}
        holiday_ids = list(holiday_date_by_id.keys())
        public_holidays = frozenset(holiday_date_by_id.values())

        brand_holiday_policies = {
            (pol.brand_id, holiday_date_by_id[pol.public_holiday_id]): HolidayPolicySpec(
                holiday_date=holiday_date_by_id[pol.public_holiday_id],
                policy_type=pol.policy_type,  # type: ignore[arg-type]
                reduced_min_staff=pol.reduced_min_staff,
                reduced_max_staff=pol.reduced_max_staff,
            )
            for pol in self.repo.load_brand_holiday_policies(holiday_ids)
            if pol.brand_id in active_brand_ids
        }

        bp_holiday_policies = {
            (pol.brand_process_id, holiday_date_by_id[pol.public_holiday_id]): HolidayPolicySpec(
                holiday_date=holiday_date_by_id[pol.public_holiday_id],
                policy_type=pol.policy_type,  # type: ignore[arg-type]
                reduced_min_staff=pol.reduced_min_staff,
                reduced_max_staff=pol.reduced_max_staff,
            )
            for pol in self.repo.load_bp_holiday_policies(holiday_ids)
            if pol.brand_process_id in active_bp_ids
        }

        employees = self.repo.load_active_employees()
        active_emp_ids = {e.id for e in employees}
        employee_specs = tuple(
            EmployeeSpec(
                employee_id=e.id,
                employee_code=e.employee_code,
                full_name=e.full_name,
                allow_cross_brand_same_day=e.allow_cross_brand_same_day,
                max_consecutive_work_days=e.max_consecutive_work_days,
                is_active=e.is_active,
            )
            for e in employees
        )

        skill_specs = tuple(
            EmployeeSkillSpec(
                employee_id=sk.employee_id,
                brand_process_id=sk.brand_process_id,
                is_primary=sk.is_primary,
                skill_rank=sk.skill_rank,
                is_active=sk.is_active,
            )
            for sk in self.repo.load_active_skills()
            if sk.employee_id in active_emp_ids and sk.brand_process_id in active_bp_ids
        )

        weekly_off_specs = tuple(
            WeeklyOffSpec(
                employee_id=wo.employee_id,
                day_of_week=wo.day_of_week,
                effective_from=wo.effective_from,
                effective_to=wo.effective_to,
            )
            for wo in self.repo.load_weekly_offs()
            if wo.employee_id in active_emp_ids
        )

        leave_specs = tuple(
            LeaveSpec(
                employee_id=lv.employee_id,
                start_date=lv.start_date,
                end_date=lv.end_date,
                status=lv.status,  # type: ignore[arg-type]
                leave_type=lv.leave_type,
            )
            for lv in self.repo.load_leaves_in_range(month_start, month_end)
            if lv.employee_id in active_emp_ids
        )

        pref_specs = tuple(
            EmployeePreferenceSpec(
                employee_id=p.employee_id,
                preferred_brand_id=p.preferred_brand_id,
                preferred_off_day=p.preferred_off_day,
                max_work_days_per_week_pref=p.max_work_days_per_week_pref,
            )
            for p in self.repo.load_preferences()
            if p.employee_id in active_emp_ids
        )

        prior_streaks = self._compute_prior_month_streaks(year, month)

        return SchedulingInput(
            year=year,
            month=month,
            brands=brand_specs,
            brand_processes=bp_specs,
            employees=employee_specs,
            operating_days=op_day_specs,
            public_holidays=public_holidays,
            brand_holiday_policies=brand_holiday_policies,
            bp_holiday_policies=bp_holiday_policies,
            skills=skill_specs,
            weekly_offs=weekly_off_specs,
            leaves=leave_specs,
            preferences=pref_specs,
            prior_consecutive_work_days=prior_streaks,
        )

    def _compute_prior_month_streaks(self, year: int, month: int) -> dict[int, int]:
        """Compute trailing consecutive work-day streaks from the previous month's roster."""
        if month == 1:
            prev_year, prev_month = year - 1, 12
        else:
            prev_year, prev_month = year, month - 1

        if prev_year < 2020:
            return {}

        prev_roster = self.repo.get_published_roster_for_period(prev_year, prev_month)
        if prev_roster is None:
            return {}

        _, prev_days = calendar.monthrange(prev_year, prev_month)
        prev_end = date(prev_year, prev_month, prev_days)
        window_start = prev_end - timedelta(days=13)  # max_consecutive_work_days <= 14

        rows = self.repo.list_assignment_dates_for_roster(
            prev_roster.id, from_date=window_start, to_date=prev_end
        )
        dates_by_emp: dict[int, set[date]] = defaultdict(set)
        for emp_id, worked_date in rows:
            dates_by_emp[emp_id].add(worked_date)

        streaks: dict[int, int] = {}
        for emp_id, worked_dates in dates_by_emp.items():
            streak = 0
            cursor = prev_end
            while cursor in worked_dates:
                streak += 1
                cursor -= timedelta(days=1)
            if streak > 0:
                streaks[emp_id] = streak
        return streaks
