"""Repository for rosters, assignments, conflicts, and scheduling input loading."""

from __future__ import annotations

from datetime import date

from sqlalchemy import Select, delete, func, select
from sqlalchemy.orm import Session

from app.repositories.pagination import paginate_select

from app.models.calendar import (
    BrandHolidayPolicy,
    BrandProcessHolidayPolicy,
    BrandProcessOperatingDay,
    PublicHoliday,
)
from app.models.employee import (
    Employee,
    EmployeeBrandProcess,
    EmployeePreference,
    EmployeeWeeklyOff,
    LeaveRequest,
)
from app.models.organization import Brand, BrandProcess
from app.models.roster import Roster, RosterAssignment, RosterConflict


class RosterRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    # --- Roster Headers ---
    def get_roster(self, roster_id: int) -> Roster | None:
        return self.db.get(Roster, roster_id)

    def get_roster_for_update(self, roster_id: int) -> Roster | None:
        return self.db.scalar(
            select(Roster).where(Roster.id == roster_id).with_for_update()
        )

    def get_latest_roster_for_period(self, year: int, month: int) -> Roster | None:
        return self.db.scalar(
            select(Roster)
            .where(Roster.year == year, Roster.month == month)
            .order_by(Roster.version.desc())
        )

    def get_published_roster_for_period(self, year: int, month: int) -> Roster | None:
        return self.db.scalar(
            select(Roster).where(
                Roster.year == year,
                Roster.month == month,
                Roster.status == "PUBLISHED",
            )
        )

    def get_published_roster_for_period_for_update(
        self, year: int, month: int
    ) -> Roster | None:
        return self.db.scalar(
            select(Roster)
            .where(
                Roster.year == year,
                Roster.month == month,
                Roster.status == "PUBLISHED",
            )
            .with_for_update()
        )

    def list_rosters_for_period(self, year: int, month: int) -> list[Roster]:
        return list(
            self.db.scalars(
                select(Roster)
                .where(Roster.year == year, Roster.month == month)
                .order_by(Roster.version.desc())
            ).all()
        )

    def _rosters_stmt(
        self,
        *,
        year: int | None = None,
        month: int | None = None,
        status: str | None = None,
    ) -> Select[tuple[Roster]]:
        stmt = select(Roster).order_by(
            Roster.year.desc(), Roster.month.desc(), Roster.version.desc()
        )
        if year is not None:
            stmt = stmt.where(Roster.year == year)
        if month is not None:
            stmt = stmt.where(Roster.month == month)
        if status is not None:
            stmt = stmt.where(Roster.status == status)
        return stmt

    def list_rosters(
        self,
        *,
        year: int | None = None,
        month: int | None = None,
        status: str | None = None,
    ) -> list[Roster]:
        return list(
            self.db.scalars(
                self._rosters_stmt(year=year, month=month, status=status)
            ).all()
        )

    def list_rosters_paginated(
        self,
        *,
        year: int | None = None,
        month: int | None = None,
        status: str | None = None,
        page: int,
        page_size: int,
    ) -> tuple[list[Roster], int]:
        return paginate_select(
            self.db,
            self._rosters_stmt(year=year, month=month, status=status),
            page=page,
            page_size=page_size,
        )

    def get_roster_detail_counts(self, roster_id: int) -> tuple[int, int, int]:
        assignment_count = int(
            self.db.scalar(
                select(func.count(RosterAssignment.id)).where(
                    RosterAssignment.roster_id == roster_id
                )
            )
            or 0
        )
        conflict_rows = self.db.execute(
            select(RosterConflict.severity, func.count(RosterConflict.id))
            .where(RosterConflict.roster_id == roster_id)
            .group_by(RosterConflict.severity)
        ).all()
        counts_by_sev = {sev: int(cnt) for sev, cnt in conflict_rows}
        return assignment_count, counts_by_sev.get("ERROR", 0), counts_by_sev.get("WARNING", 0)

    # --- Assignments & Conflicts ---
    def _assignments_stmt(
        self,
        roster_id: int,
        *,
        pod_id: int | None = None,
        brand_id: int | None = None,
        brand_process_id: int | None = None,
        employee_id: int | None = None,
    ) -> Select[tuple[RosterAssignment]]:
        stmt = (
            select(RosterAssignment)
            .where(RosterAssignment.roster_id == roster_id)
            .order_by(
                RosterAssignment.assignment_date,
                RosterAssignment.brand_process_id,
                RosterAssignment.employee_id,
            )
        )
        if pod_id is not None or brand_id is not None:
            stmt = stmt.join(BrandProcess, RosterAssignment.brand_process_id == BrandProcess.id)
            if brand_id is not None:
                stmt = stmt.where(BrandProcess.brand_id == brand_id)
            if pod_id is not None:
                stmt = stmt.join(Brand, BrandProcess.brand_id == Brand.id).where(
                    Brand.pod_id == pod_id
                )
        if brand_process_id is not None:
            stmt = stmt.where(RosterAssignment.brand_process_id == brand_process_id)
        if employee_id is not None:
            stmt = stmt.where(RosterAssignment.employee_id == employee_id)
        return stmt

    def list_assignments(
        self,
        roster_id: int,
        *,
        pod_id: int | None = None,
        brand_id: int | None = None,
        brand_process_id: int | None = None,
        employee_id: int | None = None,
    ) -> list[RosterAssignment]:
        return list(
            self.db.scalars(
                self._assignments_stmt(
                    roster_id,
                    pod_id=pod_id,
                    brand_id=brand_id,
                    brand_process_id=brand_process_id,
                    employee_id=employee_id,
                )
            ).all()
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
        return paginate_select(
            self.db,
            self._assignments_stmt(
                roster_id,
                pod_id=pod_id,
                brand_id=brand_id,
                brand_process_id=brand_process_id,
                employee_id=employee_id,
            ),
            page=page,
            page_size=page_size,
        )

    def _conflicts_stmt(
        self, roster_id: int, *, severity: str | None = None
    ) -> Select[tuple[RosterConflict]]:
        stmt = (
            select(RosterConflict)
            .where(RosterConflict.roster_id == roster_id)
            .order_by(
                RosterConflict.conflict_date,
                RosterConflict.severity,
                RosterConflict.conflict_type,
                RosterConflict.id,
            )
        )
        if severity is not None:
            stmt = stmt.where(RosterConflict.severity == severity)
        return stmt

    def list_conflicts(
        self, roster_id: int, *, severity: str | None = None
    ) -> list[RosterConflict]:
        return list(
            self.db.scalars(self._conflicts_stmt(roster_id, severity=severity)).all()
        )

    def list_conflicts_paginated(
        self,
        roster_id: int,
        *,
        severity: str | None = None,
        page: int,
        page_size: int,
    ) -> tuple[list[RosterConflict], int]:
        return paginate_select(
            self.db,
            self._conflicts_stmt(roster_id, severity=severity),
            page=page,
            page_size=page_size,
        )

    def get_assignment(self, assignment_id: int) -> RosterAssignment | None:
        return self.db.get(RosterAssignment, assignment_id)

    def get_assignment_by_key(
        self,
        roster_id: int,
        employee_id: int,
        assignment_date: date,
        brand_process_id: int,
    ) -> RosterAssignment | None:
        return self.db.scalar(
            select(RosterAssignment).where(
                RosterAssignment.roster_id == roster_id,
                RosterAssignment.employee_id == employee_id,
                RosterAssignment.assignment_date == assignment_date,
                RosterAssignment.brand_process_id == brand_process_id,
            )
        )

    def delete_conflicts_for_roster(self, roster_id: int) -> None:
        self.db.execute(
            delete(RosterConflict).where(RosterConflict.roster_id == roster_id)
        )

    def list_assignment_dates_for_roster(
        self, roster_id: int, *, from_date: date, to_date: date
    ) -> list[tuple[int, date]]:
        rows = self.db.execute(
            select(RosterAssignment.employee_id, RosterAssignment.assignment_date)
            .where(
                RosterAssignment.roster_id == roster_id,
                RosterAssignment.assignment_date >= from_date,
                RosterAssignment.assignment_date <= to_date,
            )
            .distinct()
        ).all()
        return [(row[0], row[1]) for row in rows]

    # --- Master Data Loaders for SchedulingInput ---
    def load_active_brands(self) -> list[Brand]:
        return list(
            self.db.scalars(select(Brand).where(Brand.is_active.is_(True)).order_by(Brand.id)).all()
        )

    def load_active_brand_processes(self) -> list[BrandProcess]:
        return list(
            self.db.scalars(
                select(BrandProcess)
                .where(BrandProcess.is_active.is_(True))
                .order_by(BrandProcess.priority, BrandProcess.id)
            ).all()
        )

    def load_operating_days(self) -> list[BrandProcessOperatingDay]:
        return list(self.db.scalars(select(BrandProcessOperatingDay)).all())

    def load_holidays_in_range(self, start_date: date, end_date: date) -> list[PublicHoliday]:
        return list(
            self.db.scalars(
                select(PublicHoliday).where(
                    PublicHoliday.holiday_date >= start_date,
                    PublicHoliday.holiday_date <= end_date,
                )
            ).all()
        )

    def load_brand_holiday_policies(self, holiday_ids: list[int]) -> list[BrandHolidayPolicy]:
        if not holiday_ids:
            return []
        return list(
            self.db.scalars(
                select(BrandHolidayPolicy).where(
                    BrandHolidayPolicy.public_holiday_id.in_(holiday_ids)
                )
            ).all()
        )

    def load_bp_holiday_policies(self, holiday_ids: list[int]) -> list[BrandProcessHolidayPolicy]:
        if not holiday_ids:
            return []
        return list(
            self.db.scalars(
                select(BrandProcessHolidayPolicy).where(
                    BrandProcessHolidayPolicy.public_holiday_id.in_(holiday_ids)
                )
            ).all()
        )

    def load_active_employees(self) -> list[Employee]:
        return list(
            self.db.scalars(
                select(Employee).where(Employee.is_active.is_(True)).order_by(Employee.id)
            ).all()
        )

    def load_active_skills(self) -> list[EmployeeBrandProcess]:
        return list(
            self.db.scalars(
                select(EmployeeBrandProcess).where(EmployeeBrandProcess.is_active.is_(True))
            ).all()
        )

    def load_weekly_offs(self) -> list[EmployeeWeeklyOff]:
        return list(self.db.scalars(select(EmployeeWeeklyOff)).all())

    def load_leaves_in_range(self, start_date: date, end_date: date) -> list[LeaveRequest]:
        return list(
            self.db.scalars(
                select(LeaveRequest).where(
                    LeaveRequest.start_date <= end_date,
                    LeaveRequest.end_date >= start_date,
                )
            ).all()
        )

    def load_preferences(self) -> list[EmployeePreference]:
        return list(self.db.scalars(select(EmployeePreference)).all())
