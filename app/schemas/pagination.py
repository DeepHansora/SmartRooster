"""Shared pagination schemas and validation helpers."""

from __future__ import annotations

import math
from typing import Generic, TypeVar

from fastapi import HTTPException, status
from pydantic import BaseModel

T = TypeVar("T")

ALLOWED_PAGE_SIZES: tuple[int, ...] = (10, 20, 50)
MAX_PAGE_SIZE = 50
DEFAULT_MASTER_PAGE_SIZE = 10
DEFAULT_ROSTER_LIST_PAGE_SIZE = 10
DEFAULT_ROSTER_DETAIL_PAGE_SIZE = 20


def compute_total_pages(total_count: int, page_size: int) -> int:
    if total_count <= 0:
        return 0
    return math.ceil(total_count / page_size)


def normalize_ui_page_size(value: int | None, default: int) -> int:
    if value in ALLOWED_PAGE_SIZES:
        return value
    return default


def clamp_ui_page(page: int | None, total_pages: int) -> int:
    if page is None or page < 1:
        return 1
    if total_pages > 0 and page > total_pages:
        return total_pages
    return page


class PaginatedResponse(BaseModel, Generic[T]):
    """Standard paginated API response."""

    items: list[T]
    total_count: int
    page: int
    page_size: int
    total_pages: int


def resolve_api_pagination(
    page: int | None,
    page_size: int | None,
    *,
    default_page_size: int,
) -> tuple[int, int] | None:
    """Return (page, page_size) when pagination is requested, else None for legacy list."""
    if page is None and page_size is None:
        return None
    eff_page = page if page is not None else 1
    eff_size = page_size if page_size is not None else default_page_size
    if eff_size not in ALLOWED_PAGE_SIZES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"page_size must be one of {ALLOWED_PAGE_SIZES}.",
        )
    return eff_page, eff_size
