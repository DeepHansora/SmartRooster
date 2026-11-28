"""FastAPI routes for processes."""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.organization import ProcessCreate, ProcessResponse, ProcessUpdate
from app.schemas.pagination import (
    DEFAULT_MASTER_PAGE_SIZE,
    PaginatedResponse,
    compute_total_pages,
    resolve_api_pagination,
)
from app.services.organization import OrganizationService

router = APIRouter(prefix="/api/processes", tags=["Processes"])


@router.get("", response_model=list[ProcessResponse] | PaginatedResponse[ProcessResponse])
def list_processes(
    active_only: bool = Query(default=False),
    page: int | None = Query(default=None, ge=1),
    page_size: int | None = Query(default=None, ge=1, le=50),
    db: Session = Depends(get_db),
) -> list[ProcessResponse] | PaginatedResponse[ProcessResponse]:
    svc = OrganizationService(db)
    pag = resolve_api_pagination(
        page, page_size, default_page_size=DEFAULT_MASTER_PAGE_SIZE
    )
    if pag is None:
        return svc.list_processes(active_only=active_only)
    eff_page, eff_size = pag
    items, total = svc.list_processes_paginated(
        active_only=active_only, page=eff_page, page_size=eff_size
    )
    return PaginatedResponse(
        items=items,
        total_count=total,
        page=eff_page,
        page_size=eff_size,
        total_pages=compute_total_pages(total, eff_size),
    )


@router.post("", response_model=ProcessResponse, status_code=status.HTTP_201_CREATED)
def create_process(data: ProcessCreate, db: Session = Depends(get_db)) -> ProcessResponse:
    return OrganizationService(db).create_process(data)


@router.get("/{process_id}", response_model=ProcessResponse)
def get_process(process_id: int, db: Session = Depends(get_db)) -> ProcessResponse:
    return OrganizationService(db).get_process(process_id)


@router.patch("/{process_id}", response_model=ProcessResponse)
def update_process(
    process_id: int, data: ProcessUpdate, db: Session = Depends(get_db)
) -> ProcessResponse:
    return OrganizationService(db).update_process(process_id, data)


@router.delete("/{process_id}", response_model=ProcessResponse)
def deactivate_process(process_id: int, db: Session = Depends(get_db)) -> ProcessResponse:
    return OrganizationService(db).deactivate_process(process_id)
