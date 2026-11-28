"""FastAPI routes for brands."""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.organization import BrandCreate, BrandResponse, BrandUpdate
from app.services.organization import OrganizationService

router = APIRouter(prefix="/api/brands", tags=["Brands"])


@router.get("", response_model=list[BrandResponse])
def list_brands(
    pod_id: int | None = Query(default=None),
    active_only: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> list[BrandResponse]:
    return OrganizationService(db).list_brands(pod_id=pod_id, active_only=active_only)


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
