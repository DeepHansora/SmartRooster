"""Service layer for leave requests and status transitions."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models.employee import LeaveRequest
from app.repositories.employee import EmployeeRepository
from app.repositories.leave import LeaveRepository
from app.schemas.leave import LeaveDecision, LeaveRequestCreate
from app.services.exceptions import ConflictError, NotFoundError


class LeaveService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = LeaveRepository(db)
        self.emp_repo = EmployeeRepository(db)

    def list_leaves(
        self, *, employee_id: int | None = None, status: str | None = None
    ) -> list[LeaveRequest]:
        return self.repo.list_leaves(employee_id=employee_id, status=status)

    def list_leaves_paginated(
        self,
        *,
        employee_id: int | None = None,
        status: str | None = None,
        page: int,
        page_size: int,
    ) -> tuple[list[LeaveRequest], int]:
        return self.repo.list_leaves_paginated(
            employee_id=employee_id,
            status=status,
            page=page,
            page_size=page_size,
        )

    def get_leave(self, leave_id: int) -> LeaveRequest:
        leave = self.repo.get_leave(leave_id)
        if leave is None:
            raise NotFoundError(f"LeaveRequest {leave_id} not found.")
        return leave

    def create_leave(self, data: LeaveRequestCreate) -> LeaveRequest:
        if self.emp_repo.get_employee(data.employee_id) is None:
            raise NotFoundError(f"Employee {data.employee_id} not found.")
        leave = self.repo.create_leave(
            LeaveRequest(**data.model_dump(), status="PENDING")
        )
        self.db.commit()
        self.db.refresh(leave)
        return leave

    def approve_leave(self, leave_id: int, decision: LeaveDecision) -> LeaveRequest:
        leave = self.get_leave(leave_id)
        if leave.status != "PENDING":
            raise ConflictError(
                f"Cannot approve leave in status '{leave.status}'; must be 'PENDING'."
            )
        leave.status = "APPROVED"
        leave.approved_by = decision.decided_by
        leave.approved_at = datetime.now(timezone.utc)
        if decision.reason:
            leave.reason = decision.reason
        self.db.commit()
        self.db.refresh(leave)
        return leave

    def reject_leave(self, leave_id: int, decision: LeaveDecision) -> LeaveRequest:
        leave = self.get_leave(leave_id)
        if leave.status != "PENDING":
            raise ConflictError(
                f"Cannot reject leave in status '{leave.status}'; must be 'PENDING'."
            )
        leave.status = "REJECTED"
        leave.approved_by = decision.decided_by
        leave.approved_at = datetime.now(timezone.utc)
        if decision.reason:
            leave.reason = decision.reason
        self.db.commit()
        self.db.refresh(leave)
        return leave

    def cancel_leave(self, leave_id: int, decision: LeaveDecision) -> LeaveRequest:
        leave = self.get_leave(leave_id)
        if leave.status not in ("PENDING", "APPROVED"):
            raise ConflictError(
                f"Cannot cancel leave in status '{leave.status}'; "
                "only 'PENDING' or 'APPROVED' leaves can be cancelled."
            )
        leave.status = "CANCELLED"
        leave.approved_by = decision.decided_by
        leave.approved_at = datetime.now(timezone.utc)
        if decision.reason:
            leave.reason = decision.reason
        self.db.commit()
        self.db.refresh(leave)
        return leave
