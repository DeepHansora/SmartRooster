"""Metadata registration tests for SQLAlchemy ORM models (no live DB required)."""

import app.models  # noqa: F401
from app.db.base import Base

EXPECTED_TABLES = {
    "pods",
    "brands",
    "processes",
    "brand_processes",
    "brand_process_operating_days",
    "public_holidays",
    "brand_holiday_policies",
    "brand_process_holiday_policies",
    "employees",
    "employee_brand_processes",
    "employee_weekly_offs",
    "employee_preferences",
    "leave_requests",
    "rosters",
    "roster_assignments",
    "roster_conflicts",
}


def test_all_expected_tables_registered_in_metadata() -> None:
    """Verify all 16 documented tables are registered on Base.metadata."""
    registered_tables = set(Base.metadata.tables.keys())
    assert EXPECTED_TABLES.issubset(registered_tables)
    assert len(registered_tables) == len(EXPECTED_TABLES)


def test_critical_schema_constraints_present() -> None:
    """Verify key nullable columns, defaults, and partial/unique constraints."""
    roster_conflicts = Base.metadata.tables["roster_conflicts"]
    assert roster_conflicts.c.brand_id.nullable is True

    employees = Base.metadata.tables["employees"]
    assert employees.c.allow_cross_brand_same_day.default.arg is False

    rosters = Base.metadata.tables["rosters"]
    assert "pod_id" not in rosters.c
    index_names = {idx.name for idx in rosters.indexes}
    assert "uq_one_published_roster_per_period" in index_names
