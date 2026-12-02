"""FastAPI routes for monthly roster generation and retrieval."""

from fastapi import APIRouter, Body, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.pagination import (
    DEFAULT_ROSTER_DETAIL_PAGE_SIZE,
    DEFAULT_ROSTER_LIST_PAGE_SIZE,
    PaginatedResponse,
    compute_total_pages,
    resolve_api_pagination,
)
from app.schemas.roster import (
    ConflictSeverity,
    RosterAssignmentCreate,
    RosterAssignmentReplace,
    RosterAssignmentResponse,
    RosterConflictResponse,
    RosterDetailResponse,
    RosterGenerateRequest,
    RosterPublishRequest,
    RosterRepairResponse,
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


@router.get("", response_model=list[RosterResponse] | PaginatedResponse[RosterResponse])
def list_rosters(
    year: int | None = Query(default=None, ge=2020, le=2100),
    month: int | None = Query(default=None, ge=1, le=12),
    status_filter: RosterStatus | None = Query(default=None, alias="status"),
    page: int | None = Query(default=None, ge=1),
    page_size: int | None = Query(default=None, ge=1, le=50),
    db: Session = Depends(get_db),
) -> list[RosterResponse] | PaginatedResponse[RosterResponse]:
    svc = RosterService(db)
    pag = resolve_api_pagination(
        page, page_size, default_page_size=DEFAULT_ROSTER_LIST_PAGE_SIZE
    )
    if pag is None:
        return svc.list_rosters(year=year, month=month, status=status_filter)
    eff_page, eff_size = pag
    items, total = svc.list_rosters_paginated(
        year=year, month=month, status=status_filter, page=eff_page, page_size=eff_size
    )
    return PaginatedResponse(
        items=items,
        total_count=total,
        page=eff_page,
        page_size=eff_size,
        total_pages=compute_total_pages(total, eff_size),
    )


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


@router.get(
    "/{roster_id}/assignments",
    response_model=list[RosterAssignmentResponse] | PaginatedResponse[RosterAssignmentResponse],
)
def list_roster_assignments(
    roster_id: int,
    pod_id: int | None = Query(default=None),
    brand_id: int | None = Query(default=None),
    brand_process_id: int | None = Query(default=None),
    employee_id: int | None = Query(default=None),
    page: int | None = Query(default=None, ge=1),
    page_size: int | None = Query(default=None, ge=1, le=50),
    db: Session = Depends(get_db),
) -> list[RosterAssignmentResponse] | PaginatedResponse[RosterAssignmentResponse]:
    svc = RosterService(db)
    pag = resolve_api_pagination(
        page, page_size, default_page_size=DEFAULT_ROSTER_DETAIL_PAGE_SIZE
    )
    if pag is None:
        return svc.list_assignments(
            roster_id,
            pod_id=pod_id,
            brand_id=brand_id,
            brand_process_id=brand_process_id,
            employee_id=employee_id,
        )
    eff_page, eff_size = pag
    items, total = svc.list_assignments_paginated(
        roster_id,
        pod_id=pod_id,
        brand_id=brand_id,
        brand_process_id=brand_process_id,
        employee_id=employee_id,
        page=eff_page,
        page_size=eff_size,
    )
    return PaginatedResponse(
        items=items,
        total_count=total,
        page=eff_page,
        page_size=eff_size,
        total_pages=compute_total_pages(total, eff_size),
    )


@router.get(
    "/{roster_id}/conflicts",
    response_model=list[RosterConflictResponse] | PaginatedResponse[RosterConflictResponse],
)
def list_roster_conflicts(
    roster_id: int,
    severity: ConflictSeverity | None = Query(default=None),
    page: int | None = Query(default=None, ge=1),
    page_size: int | None = Query(default=None, ge=1, le=50),
    db: Session = Depends(get_db),
) -> list[RosterConflictResponse] | PaginatedResponse[RosterConflictResponse]:
    svc = RosterService(db)
    pag = resolve_api_pagination(
        page, page_size, default_page_size=DEFAULT_ROSTER_DETAIL_PAGE_SIZE
    )
    if pag is None:
        return svc.list_conflicts(roster_id, severity=severity)
    eff_page, eff_size = pag
    items, total = svc.list_conflicts_paginated(
        roster_id, severity=severity, page=eff_page, page_size=eff_size
    )
    return PaginatedResponse(
        items=items,
        total_count=total,
        page=eff_page,
        page_size=eff_size,
        total_pages=compute_total_pages(total, eff_size),
    )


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


@router.post("/{roster_id}/publish", response_model=RosterResponse)
def publish_roster(
    roster_id: int,
    data: RosterPublishRequest = Body(default_factory=RosterPublishRequest),
    db: Session = Depends(get_db),
) -> RosterResponse:
    return RosterService(db).publish_roster(roster_id, data)


@router.post("/{roster_id}/repair", response_model=RosterRepairResponse)
def repair_draft_roster(
    roster_id: int, db: Session = Depends(get_db)
) -> RosterRepairResponse:
    return RosterService(db).repair_draft_roster(roster_id)
