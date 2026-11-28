"""FastAPI routes for brand-process configurations."""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.organization import (
    BrandProcessCreate,
    BrandProcessResponse,
    BrandProcessUpdate,
)
from app.services.organization import OrganizationService

router = APIRouter(prefix="/api/brand-processes", tags=["Brand Processes"])


@router.get("", response_model=list[BrandProcessResponse])
def list_brand_processes(
    brand_id: int | None = Query(default=None),
    process_id: int | None = Query(default=None),
    active_only: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> list[BrandProcessResponse]:
    return OrganizationService(db).list_brand_processes(
        brand_id=brand_id, process_id=process_id, active_only=active_only
    )


@router.post(
    "", response_model=BrandProcessResponse, status_code=status.HTTP_201_CREATED
)
def create_brand_process(
    data: BrandProcessCreate, db: Session = Depends(get_db)
) -> BrandProcessResponse:
    return OrganizationService(db).create_brand_process(data)


@router.get("/{brand_process_id}", response_model=BrandProcessResponse)
def get_brand_process(
    brand_process_id: int, db: Session = Depends(get_db)
) -> BrandProcessResponse:
    return OrganizationService(db).get_brand_process(brand_process_id)


@router.patch("/{brand_process_id}", response_model=BrandProcessResponse)
def update_brand_process(
    brand_process_id: int, data: BrandProcessUpdate, db: Session = Depends(get_db)
) -> BrandProcessResponse:
    return OrganizationService(db).update_brand_process(brand_process_id, data)


@router.delete("/{brand_process_id}", response_model=BrandProcessResponse)
def deactivate_brand_process(
    brand_process_id: int, db: Session = Depends(get_db)
) -> BrandProcessResponse:
    return OrganizationService(db).deactivate_brand_process(brand_process_id)
