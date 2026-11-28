"""Repository for employee leave requests."""

from __future__ import annotations

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.models.employee import LeaveRequest
from app.repositories.pagination import paginate_select


class LeaveRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_leave(self, leave_id: int) -> LeaveRequest | None:
        return self.db.get(LeaveRequest, leave_id)

    def _leaves_stmt(
        self, *, employee_id: int | None = None, status: str | None = None
    ) -> Select[tuple[LeaveRequest]]:
        stmt = select(LeaveRequest).order_by(
            LeaveRequest.start_date.desc(), LeaveRequest.id.desc()
        )
        if employee_id is not None:
            stmt = stmt.where(LeaveRequest.employee_id == employee_id)
        if status is not None:
            stmt = stmt.where(LeaveRequest.status == status)
        return stmt

    def list_leaves(
        self, *, employee_id: int | None = None, status: str | None = None
    ) -> list[LeaveRequest]:
        return list(
            self.db.scalars(
                self._leaves_stmt(employee_id=employee_id, status=status)
            ).all()
        )

    def list_leaves_paginated(
        self,
        *,
        employee_id: int | None = None,
        status: str | None = None,
        page: int,
        page_size: int,
    ) -> tuple[list[LeaveRequest], int]:
        return paginate_select(
            self.db,
            self._leaves_stmt(employee_id=employee_id, status=status),
            page=page,
            page_size=page_size,
        )

    def create_leave(self, leave: LeaveRequest) -> LeaveRequest:
        self.db.add(leave)
        self.db.flush()
        self.db.refresh(leave)
        return leave
