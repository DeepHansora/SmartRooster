"""FastAPI routes for operational pods."""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.organization import PodCreate, PodResponse, PodUpdate
from app.schemas.pagination import (
    DEFAULT_MASTER_PAGE_SIZE,
    PaginatedResponse,
    compute_total_pages,
    resolve_api_pagination,
)
from app.services.organization import OrganizationService

router = APIRouter(prefix="/api/pods", tags=["Pods"])


@router.get("", response_model=list[PodResponse] | PaginatedResponse[PodResponse])
def list_pods(
    active_only: bool = Query(default=False),
    page: int | None = Query(default=None, ge=1),
    page_size: int | None = Query(default=None, ge=1, le=50),
    db: Session = Depends(get_db),
) -> list[PodResponse] | PaginatedResponse[PodResponse]:
    svc = OrganizationService(db)
    pag = resolve_api_pagination(
        page, page_size, default_page_size=DEFAULT_MASTER_PAGE_SIZE
    )
    if pag is None:
        return svc.list_pods(active_only=active_only)
    eff_page, eff_size = pag
    items, total = svc.list_pods_paginated(
        active_only=active_only, page=eff_page, page_size=eff_size
    )
    return PaginatedResponse(
        items=items,
        total_count=total,
        page=eff_page,
        page_size=eff_size,
        total_pages=compute_total_pages(total, eff_size),
    )


@router.post("", response_model=PodResponse, status_code=status.HTTP_201_CREATED)
def create_pod(data: PodCreate, db: Session = Depends(get_db)) -> PodResponse:
    return OrganizationService(db).create_pod(data)


@router.get("/{pod_id}", response_model=PodResponse)
def get_pod(pod_id: int, db: Session = Depends(get_db)) -> PodResponse:
    return OrganizationService(db).get_pod(pod_id)


@router.patch("/{pod_id}", response_model=PodResponse)
def update_pod(
    pod_id: int, data: PodUpdate, db: Session = Depends(get_db)
) -> PodResponse:
    return OrganizationService(db).update_pod(pod_id, data)


@router.delete("/{pod_id}", response_model=PodResponse)
def deactivate_pod(pod_id: int, db: Session = Depends(get_db)) -> PodResponse:
    return OrganizationService(db).deactivate_pod(pod_id)
