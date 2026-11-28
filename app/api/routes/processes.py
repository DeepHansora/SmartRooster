"""FastAPI routes for processes."""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.organization import ProcessCreate, ProcessResponse, ProcessUpdate
from app.services.organization import OrganizationService

router = APIRouter(prefix="/api/processes", tags=["Processes"])


@router.get("", response_model=list[ProcessResponse])
def list_processes(
    active_only: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> list[ProcessResponse]:
    return OrganizationService(db).list_processes(active_only=active_only)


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
