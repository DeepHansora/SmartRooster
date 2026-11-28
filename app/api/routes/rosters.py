"""FastAPI routes for monthly roster generation and retrieval."""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.roster import (
    ConflictSeverity,
    RosterAssignmentCreate,
    RosterAssignmentReplace,
    RosterAssignmentResponse,
    RosterConflictResponse,
    RosterDetailResponse,
    RosterGenerateRequest,
    RosterResponse,
    RosterStatus,
)
from app.services.roster import RosterService

router = APIRouter(prefix="/api/rosters", tags=["Rosters"])


@router.post(
    "/generate",
    response_model=RosterResponse,
    status_code=status.HTTP_201_CREATED,
)
def generate_monthly_roster(
    data: RosterGenerateRequest, db: Session = Depends(get_db)
) -> RosterResponse:
    return RosterService(db).generate_monthly_roster(data)


@router.get("", response_model=list[RosterResponse])
def list_rosters(
    year: int | None = Query(default=None, ge=2020, le=2100),
    month: int | None = Query(default=None, ge=1, le=12),
    status_filter: RosterStatus | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
) -> list[RosterResponse]:
    return RosterService(db).list_rosters(year=year, month=month, status=status_filter)


@router.get("/{roster_id}", response_model=RosterDetailResponse)
def get_roster(roster_id: int, db: Session = Depends(get_db)) -> RosterDetailResponse:
    svc = RosterService(db)
    roster = svc.get_roster(roster_id)
    assignment_count, error_count, warning_count = svc.get_roster_detail_counts(
        roster_id
    )
    return RosterDetailResponse(
        id=roster.id,
        year=roster.year,
        month=roster.month,
        version=roster.version,
        status=roster.status,  # type: ignore[arg-type]
        parent_roster_id=roster.parent_roster_id,
        has_blocking_conflicts=roster.has_blocking_conflicts,
        generated_by=roster.generated_by,
        generated_at=roster.generated_at,
        published_by=roster.published_by,
        published_at=roster.published_at,
        notes=roster.notes,
        assignment_count=assignment_count,
        error_count=error_count,
        warning_count=warning_count,
    )


@router.get("/{roster_id}/assignments", response_model=list[RosterAssignmentResponse])
def list_roster_assignments(
    roster_id: int,
    pod_id: int | None = Query(default=None),
    brand_id: int | None = Query(default=None),
    brand_process_id: int | None = Query(default=None),
    employee_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[RosterAssignmentResponse]:
    return RosterService(db).list_assignments(
        roster_id,
        pod_id=pod_id,
        brand_id=brand_id,
        brand_process_id=brand_process_id,
        employee_id=employee_id,
    )


@router.get("/{roster_id}/conflicts", response_model=list[RosterConflictResponse])
def list_roster_conflicts(
    roster_id: int,
    severity: ConflictSeverity | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[RosterConflictResponse]:
    return RosterService(db).list_conflicts(roster_id, severity=severity)


@router.post(
    "/{roster_id}/assignments",
    response_model=RosterAssignmentResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_roster_assignment(
    roster_id: int, data: RosterAssignmentCreate, db: Session = Depends(get_db)
) -> RosterAssignmentResponse:
    return RosterService(db).add_assignment(roster_id, data)


@router.patch(
    "/{roster_id}/assignments/{assignment_id}",
    response_model=RosterAssignmentResponse,
)
def replace_roster_assignment(
    roster_id: int,
    assignment_id: int,
    data: RosterAssignmentReplace,
    db: Session = Depends(get_db),
) -> RosterAssignmentResponse:
    return RosterService(db).replace_assignment_employee(roster_id, assignment_id, data)


@router.delete(
    "/{roster_id}/assignments/{assignment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_roster_assignment(
    roster_id: int, assignment_id: int, db: Session = Depends(get_db)
) -> None:
    RosterService(db).remove_assignment(roster_id, assignment_id)
