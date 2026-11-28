"""Repository for employees, skills, weekly offs, and preferences."""

from __future__ import annotations

from datetime import date

from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session

from app.models.employee import (
    Employee,
    EmployeeBrandProcess,
    EmployeePreference,
    EmployeeWeeklyOff,
)
from app.repositories.pagination import paginate_select


class EmployeeRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    # --- Employees ---
    def get_employee(self, employee_id: int) -> Employee | None:
        return self.db.get(Employee, employee_id)

    def get_employee_by_code_or_email(
        self, employee_code: str, email: str
    ) -> Employee | None:
        return self.db.scalar(
            select(Employee).where(
                (Employee.employee_code == employee_code) | (Employee.email == email)
            )
        )

    def _employees_stmt(
        self,
        *,
        pod_id: int | None = None,
        active_only: bool = False,
        q: str | None = None,
    ) -> Select[tuple[Employee]]:
        stmt = select(Employee).order_by(Employee.id)
        if pod_id is not None:
            stmt = stmt.where(Employee.pod_id == pod_id)
        if active_only:
            stmt = stmt.where(Employee.is_active.is_(True))
        if q and q.strip():
            pattern = f"%{q.strip()}%"
            stmt = stmt.where(
                or_(
                    Employee.full_name.ilike(pattern),
                    Employee.employee_code.ilike(pattern),
                )
            )
        return stmt

    def list_employees(
        self,
        *,
        pod_id: int | None = None,
        active_only: bool = False,
        q: str | None = None,
    ) -> list[Employee]:
        return list(
            self.db.scalars(
                self._employees_stmt(pod_id=pod_id, active_only=active_only, q=q)
            ).all()
        )

    def list_employees_paginated(
        self,
        *,
        pod_id: int | None = None,
        active_only: bool = False,
        q: str | None = None,
        page: int,
        page_size: int,
    ) -> tuple[list[Employee], int]:
        return paginate_select(
            self.db,
            self._employees_stmt(pod_id=pod_id, active_only=active_only, q=q),
            page=page,
            page_size=page_size,
        )

    def create_employee(self, employee: Employee) -> Employee:
        self.db.add(employee)
        self.db.flush()
        self.db.refresh(employee)
        return employee

    # --- Skills (EmployeeBrandProcess) ---
    def get_skill(
        self, employee_id: int, brand_process_id: int
    ) -> EmployeeBrandProcess | None:
        return self.db.scalar(
            select(EmployeeBrandProcess).where(
                EmployeeBrandProcess.employee_id == employee_id,
                EmployeeBrandProcess.brand_process_id == brand_process_id,
            )
        )

    def list_skills(
        self, employee_id: int, *, active_only: bool = False
    ) -> list[EmployeeBrandProcess]:
        stmt = (
            select(EmployeeBrandProcess)
            .where(EmployeeBrandProcess.employee_id == employee_id)
            .order_by(EmployeeBrandProcess.skill_rank, EmployeeBrandProcess.id)
        )
        if active_only:
            stmt = stmt.where(EmployeeBrandProcess.is_active.is_(True))
        return list(self.db.scalars(stmt).all())

    def save_skill(self, skill: EmployeeBrandProcess) -> EmployeeBrandProcess:
        self.db.add(skill)
        self.db.flush()
        self.db.refresh(skill)
        return skill

    # --- Weekly Offs ---
    def get_weekly_off(self, weekly_off_id: int) -> EmployeeWeeklyOff | None:
        return self.db.get(EmployeeWeeklyOff, weekly_off_id)

    def get_weekly_off_by_key(
        self, employee_id: int, day_of_week: int, effective_from: date
    ) -> EmployeeWeeklyOff | None:
        return self.db.scalar(
            select(EmployeeWeeklyOff).where(
                EmployeeWeeklyOff.employee_id == employee_id,
                EmployeeWeeklyOff.day_of_week == day_of_week,
                EmployeeWeeklyOff.effective_from == effective_from,
            )
        )

    def list_weekly_offs(
        self, employee_id: int, *, on_date: date | None = None
    ) -> list[EmployeeWeeklyOff]:
        stmt = (
            select(EmployeeWeeklyOff)
            .where(EmployeeWeeklyOff.employee_id == employee_id)
            .order_by(EmployeeWeeklyOff.effective_from, EmployeeWeeklyOff.day_of_week)
        )
        if on_date is not None:
            stmt = stmt.where(
                EmployeeWeeklyOff.effective_from <= on_date,
                (EmployeeWeeklyOff.effective_to.is_(None))
                | (EmployeeWeeklyOff.effective_to >= on_date),
            )
        return list(self.db.scalars(stmt).all())

    def create_weekly_off(self, weekly_off: EmployeeWeeklyOff) -> EmployeeWeeklyOff:
        self.db.add(weekly_off)
        self.db.flush()
        self.db.refresh(weekly_off)
        return weekly_off

    def delete_weekly_off(self, weekly_off: EmployeeWeeklyOff) -> None:
        self.db.delete(weekly_off)
        self.db.flush()

    # --- Preferences ---
    def get_preference(self, employee_id: int) -> EmployeePreference | None:
        return self.db.scalar(
            select(EmployeePreference).where(
                EmployeePreference.employee_id == employee_id
            )
        )

    def save_preference(self, pref: EmployeePreference) -> EmployeePreference:
        self.db.add(pref)
        self.db.flush()
        self.db.refresh(pref)
        return pref
