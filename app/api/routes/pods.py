"""FastAPI routes for operational pods."""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.organization import PodCreate, PodResponse, PodUpdate
from app.services.organization import OrganizationService

router = APIRouter(prefix="/api/pods", tags=["Pods"])


@router.get("", response_model=list[PodResponse])
def list_pods(
    active_only: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> list[PodResponse]:
    return OrganizationService(db).list_pods(active_only=active_only)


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
