"""Repository for employee leave requests."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.employee import LeaveRequest


class LeaveRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_leave(self, leave_id: int) -> LeaveRequest | None:
        return self.db.get(LeaveRequest, leave_id)

    def list_leaves(
        self, *, employee_id: int | None = None, status: str | None = None
    ) -> list[LeaveRequest]:
        stmt = select(LeaveRequest).order_by(
            LeaveRequest.start_date.desc(), LeaveRequest.id.desc()
        )
        if employee_id is not None:
            stmt = stmt.where(LeaveRequest.employee_id == employee_id)
        if status is not None:
            stmt = stmt.where(LeaveRequest.status == status)
        return list(self.db.scalars(stmt).all())

    def create_leave(self, leave: LeaveRequest) -> LeaveRequest:
        self.db.add(leave)
        self.db.flush()
        self.db.refresh(leave)
        return leave
