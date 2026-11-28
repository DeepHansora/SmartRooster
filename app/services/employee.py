"""Service layer for employee profiles, skills, weekly offs, and preferences."""

from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from app.models.employee import (
    Employee,
    EmployeeBrandProcess,
    EmployeePreference,
    EmployeeWeeklyOff,
)
from app.repositories.employee import EmployeeRepository
from app.repositories.organization import OrganizationRepository
from app.schemas.employee import (
    EmployeeCreate,
    EmployeePreferenceUpsert,
    EmployeeSkillCreate,
    EmployeeSkillUpdate,
    EmployeeUpdate,
    WeeklyOffCreate,
)
from app.services.exceptions import ConflictError, NotFoundError


class EmployeeService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = EmployeeRepository(db)
        self.org_repo = OrganizationRepository(db)

    def _ensure_pod(self, pod_id: int | None) -> None:
        if pod_id is not None and self.org_repo.get_pod(pod_id) is None:
            raise NotFoundError(f"Pod {pod_id} not found.")

    # --- Profiles ---
    def list_employees(
        self,
        *,
        pod_id: int | None = None,
        active_only: bool = False,
        q: str | None = None,
    ) -> list[Employee]:
        return self.repo.list_employees(pod_id=pod_id, active_only=active_only, q=q)

    def list_employees_paginated(
        self,
        *,
        pod_id: int | None = None,
        active_only: bool = False,
        q: str | None = None,
        page: int,
        page_size: int,
    ) -> tuple[list[Employee], int]:
        return self.repo.list_employees_paginated(
            pod_id=pod_id,
            active_only=active_only,
            q=q,
            page=page,
            page_size=page_size,
        )

    def get_employee(self, employee_id: int) -> Employee:
        emp = self.repo.get_employee(employee_id)
        if emp is None:
            raise NotFoundError(f"Employee {employee_id} not found.")
        return emp

    def create_employee(self, data: EmployeeCreate) -> Employee:
        self._ensure_pod(data.pod_id)
        if (
            self.repo.get_employee_by_code_or_email(data.employee_code, data.email)
            is not None
        ):
            raise ConflictError(
                f"Employee with code '{data.employee_code}' or email '{data.email}' already exists."
            )
        emp = self.repo.create_employee(Employee(**data.model_dump()))
        self.db.commit()
        self.db.refresh(emp)
        return emp

    def update_employee(self, employee_id: int, data: EmployeeUpdate) -> Employee:
        emp = self.get_employee(employee_id)
        updates = data.model_dump(exclude_unset=True)
        if "pod_id" in updates:
            self._ensure_pod(updates["pod_id"])

        new_code = updates.get("employee_code", emp.employee_code)
        new_email = updates.get("email", emp.email)
        existing = self.repo.get_employee_by_code_or_email(new_code, new_email)
        if existing is not None and existing.id != emp.id:
            raise ConflictError(
                f"Employee with code '{new_code}' or email '{new_email}' already exists."
            )

        for field, value in updates.items():
            setattr(emp, field, value)
        self.db.commit()
        self.db.refresh(emp)
        return emp

    def deactivate_employee(self, employee_id: int) -> Employee:
        emp = self.get_employee(employee_id)
        emp.is_active = False
        self.db.commit()
        self.db.refresh(emp)
        return emp

    # --- Skills (EmployeeBrandProcess) ---
    def list_skills(
        self, employee_id: int, *, active_only: bool = False
    ) -> list[EmployeeBrandProcess]:
        self.get_employee(employee_id)
        return self.repo.list_skills(employee_id, active_only=active_only)

    def assign_skill(
        self, employee_id: int, data: EmployeeSkillCreate
    ) -> EmployeeBrandProcess:
        self.get_employee(employee_id)
        if self.org_repo.get_brand_process(data.brand_process_id) is None:
            raise NotFoundError(f"BrandProcess {data.brand_process_id} not found.")
        if self.repo.get_skill(employee_id, data.brand_process_id) is not None:
            raise ConflictError(
                f"Employee {employee_id} is already mapped to brand_process {data.brand_process_id}."
            )
        skill = self.repo.save_skill(
            EmployeeBrandProcess(employee_id=employee_id, **data.model_dump())
        )
        self.db.commit()
        self.db.refresh(skill)
        return skill

    def update_skill(
        self, employee_id: int, brand_process_id: int, data: EmployeeSkillUpdate
    ) -> EmployeeBrandProcess:
        skill = self.repo.get_skill(employee_id, brand_process_id)
        if skill is None:
            raise NotFoundError(
                f"Skill mapping for employee {employee_id} and brand_process {brand_process_id} not found."
            )
        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(skill, field, value)
        self.db.commit()
        self.db.refresh(skill)
        return skill

    def deactivate_skill(
        self, employee_id: int, brand_process_id: int
    ) -> EmployeeBrandProcess:
        skill = self.repo.get_skill(employee_id, brand_process_id)
        if skill is None:
            raise NotFoundError(
                f"Skill mapping for employee {employee_id} and brand_process {brand_process_id} not found."
            )
        skill.is_active = False
        self.db.commit()
        self.db.refresh(skill)
        return skill

    # --- Weekly Offs ---
    def list_weekly_offs(
        self, employee_id: int, *, on_date: date | None = None
    ) -> list[EmployeeWeeklyOff]:
        self.get_employee(employee_id)
        return self.repo.list_weekly_offs(employee_id, on_date=on_date)

    def add_weekly_off(
        self, employee_id: int, data: WeeklyOffCreate
    ) -> EmployeeWeeklyOff:
        self.get_employee(employee_id)
        if (
            self.repo.get_weekly_off_by_key(
                employee_id, data.day_of_week, data.effective_from
            )
            is not None
        ):
            raise ConflictError(
                f"Weekly off for day {data.day_of_week} starting {data.effective_from} "
                f"already exists for employee {employee_id}."
            )
        weekly_off = self.repo.create_weekly_off(
            EmployeeWeeklyOff(employee_id=employee_id, **data.model_dump())
        )
        self.db.commit()
        self.db.refresh(weekly_off)
        return weekly_off

    def delete_weekly_off(self, employee_id: int, weekly_off_id: int) -> None:
        self.get_employee(employee_id)
        weekly_off = self.repo.get_weekly_off(weekly_off_id)
        if weekly_off is None or weekly_off.employee_id != employee_id:
            raise NotFoundError(
                f"Weekly off {weekly_off_id} for employee {employee_id} not found."
            )
        self.repo.delete_weekly_off(weekly_off)
        self.db.commit()

    # --- Preferences ---
    def get_preference(self, employee_id: int) -> EmployeePreference:
        self.get_employee(employee_id)
        pref = self.repo.get_preference(employee_id)
        if pref is None:
            raise NotFoundError(
                f"Preferences not configured for employee {employee_id}."
            )
        return pref

    def upsert_preference(
        self, employee_id: int, data: EmployeePreferenceUpsert
    ) -> EmployeePreference:
        self.get_employee(employee_id)
        if (
            data.preferred_brand_id is not None
            and self.org_repo.get_brand(data.preferred_brand_id) is None
        ):
            raise NotFoundError(f"Brand {data.preferred_brand_id} not found.")

        pref = self.repo.get_preference(employee_id)
        if pref is None:
            pref = EmployeePreference(employee_id=employee_id, **data.model_dump())
        else:
            pref.preferred_brand_id = data.preferred_brand_id
            pref.preferred_off_day = data.preferred_off_day
            pref.max_work_days_per_week_pref = data.max_work_days_per_week_pref
            pref.notes = data.notes

        saved = self.repo.save_preference(pref)
        self.db.commit()
        self.db.refresh(saved)
        return saved
