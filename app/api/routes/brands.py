"""FastAPI routes for brands."""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.organization import BrandCreate, BrandResponse, BrandUpdate
from app.schemas.pagination import (
    DEFAULT_MASTER_PAGE_SIZE,
    PaginatedResponse,
    compute_total_pages,
    resolve_api_pagination,
)
from app.services.organization import OrganizationService

router = APIRouter(prefix="/api/brands", tags=["Brands"])


@router.get("", response_model=list[BrandResponse] | PaginatedResponse[BrandResponse])
def list_brands(
    pod_id: int | None = Query(default=None),
    active_only: bool = Query(default=False),
    page: int | None = Query(default=None, ge=1),
    page_size: int | None = Query(default=None, ge=1, le=50),
    db: Session = Depends(get_db),
) -> list[BrandResponse] | PaginatedResponse[BrandResponse]:
    svc = OrganizationService(db)
    pag = resolve_api_pagination(
        page, page_size, default_page_size=DEFAULT_MASTER_PAGE_SIZE
    )
    if pag is None:
        return svc.list_brands(pod_id=pod_id, active_only=active_only)
    eff_page, eff_size = pag
    items, total = svc.list_brands_paginated(
        pod_id=pod_id, active_only=active_only, page=eff_page, page_size=eff_size
    )
    return PaginatedResponse(
        items=items,
        total_count=total,
        page=eff_page,
        page_size=eff_size,
        total_pages=compute_total_pages(total, eff_size),
    )


@router.post("", response_model=BrandResponse, status_code=status.HTTP_201_CREATED)
def create_brand(data: BrandCreate, db: Session = Depends(get_db)) -> BrandResponse:
    return OrganizationService(db).create_brand(data)


@router.get("/{brand_id}", response_model=BrandResponse)
def get_brand(brand_id: int, db: Session = Depends(get_db)) -> BrandResponse:
    return OrganizationService(db).get_brand(brand_id)


@router.patch("/{brand_id}", response_model=BrandResponse)
def update_brand(
    brand_id: int, data: BrandUpdate, db: Session = Depends(get_db)
) -> BrandResponse:
    return OrganizationService(db).update_brand(brand_id, data)


@router.delete("/{brand_id}", response_model=BrandResponse)
def deactivate_brand(brand_id: int, db: Session = Depends(get_db)) -> BrandResponse:
    return OrganizationService(db).deactivate_brand(brand_id)
