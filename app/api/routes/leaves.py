"""FastAPI routes for leave requests and status transitions."""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.leave import (
    LeaveDecision,
    LeaveRequestCreate,
    LeaveRequestResponse,
    LeaveStatus,
)
from app.schemas.pagination import (
    DEFAULT_MASTER_PAGE_SIZE,
    PaginatedResponse,
    compute_total_pages,
    resolve_api_pagination,
)
from app.services.leave import LeaveService

router = APIRouter(prefix="/api/leaves", tags=["Leaves"])


@router.get("", response_model=list[LeaveRequestResponse] | PaginatedResponse[LeaveRequestResponse])
def list_leaves(
    employee_id: int | None = Query(default=None),
    status_filter: LeaveStatus | None = Query(default=None, alias="status"),
    page: int | None = Query(default=None, ge=1),
    page_size: int | None = Query(default=None, ge=1, le=50),
    db: Session = Depends(get_db),
) -> list[LeaveRequestResponse] | PaginatedResponse[LeaveRequestResponse]:
    svc = LeaveService(db)
    pag = resolve_api_pagination(
        page, page_size, default_page_size=DEFAULT_MASTER_PAGE_SIZE
    )
    if pag is None:
        return svc.list_leaves(employee_id=employee_id, status=status_filter)
    eff_page, eff_size = pag
    items, total = svc.list_leaves_paginated(
        employee_id=employee_id, status=status_filter, page=eff_page, page_size=eff_size
    )
    return PaginatedResponse(
        items=items,
        total_count=total,
        page=eff_page,
        page_size=eff_size,
        total_pages=compute_total_pages(total, eff_size),
    )


@router.post("", response_model=LeaveRequestResponse, status_code=status.HTTP_201_CREATED)
def create_leave(
    data: LeaveRequestCreate, db: Session = Depends(get_db)
) -> LeaveRequestResponse:
    return LeaveService(db).create_leave(data)


@router.get("/{leave_id}", response_model=LeaveRequestResponse)
def get_leave(leave_id: int, db: Session = Depends(get_db)) -> LeaveRequestResponse:
    return LeaveService(db).get_leave(leave_id)


@router.post("/{leave_id}/approve", response_model=LeaveRequestResponse)
def approve_leave(
    leave_id: int, decision: LeaveDecision, db: Session = Depends(get_db)
) -> LeaveRequestResponse:
    return LeaveService(db).approve_leave(leave_id, decision)


@router.post("/{leave_id}/reject", response_model=LeaveRequestResponse)
def reject_leave(
    leave_id: int, decision: LeaveDecision, db: Session = Depends(get_db)
) -> LeaveRequestResponse:
    return LeaveService(db).reject_leave(leave_id, decision)


@router.post("/{leave_id}/cancel", response_model=LeaveRequestResponse)
def cancel_leave(
    leave_id: int, decision: LeaveDecision, db: Session = Depends(get_db)
) -> LeaveRequestResponse:
    return LeaveService(db).cancel_leave(leave_id, decision)
