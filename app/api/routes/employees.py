"""FastAPI routes for employees, skills, weekly offs, and preferences."""

from datetime import date

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.employee import (
    EmployeeCreate,
    EmployeePreferenceResponse,
    EmployeePreferenceUpsert,
    EmployeeResponse,
    EmployeeSkillCreate,
    EmployeeSkillResponse,
    EmployeeSkillUpdate,
    EmployeeUpdate,
    WeeklyOffCreate,
    WeeklyOffResponse,
)
from app.schemas.pagination import (
    DEFAULT_MASTER_PAGE_SIZE,
    PaginatedResponse,
    compute_total_pages,
    resolve_api_pagination,
)
from app.services.employee import EmployeeService

router = APIRouter(prefix="/api/employees", tags=["Employees"])


@router.get("", response_model=list[EmployeeResponse] | PaginatedResponse[EmployeeResponse])
def list_employees(
    pod_id: int | None = Query(default=None),
    active_only: bool = Query(default=False),
    q: str | None = Query(default=None),
    page: int | None = Query(default=None, ge=1),
    page_size: int | None = Query(default=None, ge=1, le=50),
    db: Session = Depends(get_db),
) -> list[EmployeeResponse] | PaginatedResponse[EmployeeResponse]:
    svc = EmployeeService(db)
    pag = resolve_api_pagination(
        page, page_size, default_page_size=DEFAULT_MASTER_PAGE_SIZE
    )
    if pag is None:
        return svc.list_employees(pod_id=pod_id, active_only=active_only, q=q)
    eff_page, eff_size = pag
    items, total = svc.list_employees_paginated(
        pod_id=pod_id, active_only=active_only, q=q, page=eff_page, page_size=eff_size
    )
    return PaginatedResponse(
        items=items,
        total_count=total,
        page=eff_page,
        page_size=eff_size,
        total_pages=compute_total_pages(total, eff_size),
    )


@router.post("", response_model=EmployeeResponse, status_code=status.HTTP_201_CREATED)
def create_employee(
    data: EmployeeCreate, db: Session = Depends(get_db)
) -> EmployeeResponse:
    return EmployeeService(db).create_employee(data)


@router.get("/{employee_id}", response_model=EmployeeResponse)
def get_employee(employee_id: int, db: Session = Depends(get_db)) -> EmployeeResponse:
    return EmployeeService(db).get_employee(employee_id)


@router.patch("/{employee_id}", response_model=EmployeeResponse)
def update_employee(
    employee_id: int, data: EmployeeUpdate, db: Session = Depends(get_db)
) -> EmployeeResponse:
    return EmployeeService(db).update_employee(employee_id, data)


@router.delete("/{employee_id}", response_model=EmployeeResponse)
def deactivate_employee(
    employee_id: int, db: Session = Depends(get_db)
) -> EmployeeResponse:
    return EmployeeService(db).deactivate_employee(employee_id)


@router.get("/{employee_id}/skills", response_model=list[EmployeeSkillResponse])
def list_employee_skills(
    employee_id: int,
    active_only: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> list[EmployeeSkillResponse]:
    return EmployeeService(db).list_skills(employee_id, active_only=active_only)


@router.post(
    "/{employee_id}/skills",
    response_model=EmployeeSkillResponse,
    status_code=status.HTTP_201_CREATED,
)
def assign_employee_skill(
    employee_id: int, data: EmployeeSkillCreate, db: Session = Depends(get_db)
) -> EmployeeSkillResponse:
    return EmployeeService(db).assign_skill(employee_id, data)


@router.patch(
    "/{employee_id}/skills/{brand_process_id}",
    response_model=EmployeeSkillResponse,
)
def update_employee_skill(
    employee_id: int,
    brand_process_id: int,
    data: EmployeeSkillUpdate,
    db: Session = Depends(get_db),
) -> EmployeeSkillResponse:
    return EmployeeService(db).update_skill(employee_id, brand_process_id, data)


@router.delete(
    "/{employee_id}/skills/{brand_process_id}",
    response_model=EmployeeSkillResponse,
)
def deactivate_employee_skill(
    employee_id: int, brand_process_id: int, db: Session = Depends(get_db)
) -> EmployeeSkillResponse:
    return EmployeeService(db).deactivate_skill(employee_id, brand_process_id)


@router.get("/{employee_id}/weekly-offs", response_model=list[WeeklyOffResponse])
def list_weekly_offs(
    employee_id: int,
    on_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[WeeklyOffResponse]:
    return EmployeeService(db).list_weekly_offs(employee_id, on_date=on_date)


@router.post(
    "/{employee_id}/weekly-offs",
    response_model=WeeklyOffResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_weekly_off(
    employee_id: int, data: WeeklyOffCreate, db: Session = Depends(get_db)
) -> WeeklyOffResponse:
    return EmployeeService(db).add_weekly_off(employee_id, data)


@router.delete(
    "/{employee_id}/weekly-offs/{weekly_off_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_weekly_off(
    employee_id: int, weekly_off_id: int, db: Session = Depends(get_db)
) -> None:
    EmployeeService(db).delete_weekly_off(employee_id, weekly_off_id)


@router.get("/{employee_id}/preferences", response_model=EmployeePreferenceResponse)
def get_employee_preferences(
    employee_id: int, db: Session = Depends(get_db)
) -> EmployeePreferenceResponse:
    return EmployeeService(db).get_preference(employee_id)


@router.put("/{employee_id}/preferences", response_model=EmployeePreferenceResponse)
def upsert_employee_preferences(
    employee_id: int, data: EmployeePreferenceUpsert, db: Session = Depends(get_db)
) -> EmployeePreferenceResponse:
    return EmployeeService(db).upsert_preference(employee_id, data)
