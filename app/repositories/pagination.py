"""Reusable SQLAlchemy 2.0 server-side LIMIT/OFFSET pagination helper."""

from __future__ import annotations

from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session


def paginate_select(
    db: Session,
    stmt: Select[Any],
    *,
    page: int,
    page_size: int,
) -> tuple[list[Any], int]:
    """Execute COUNT(*) and LIMIT/OFFSET on a SQLAlchemy Select statement."""
    count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
    total_count = int(db.scalar(count_stmt) or 0)
    offset = (page - 1) * page_size
    items = list(db.scalars(stmt.limit(page_size).offset(offset)).all())
    return items, total_count
