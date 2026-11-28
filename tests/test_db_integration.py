"""PostgreSQL integration tests for seed data, relationships, and constraints.

Uses an outer database transaction + SAVEPOINT rollback per test so the
development database is never modified or truncated.
"""

from __future__ import annotations

from collections.abc import Generator
from datetime import date

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.seed import seed_all
from app.db.session import engine
from app.models import (
    Brand,
    BrandProcess,
    BrandProcessOperatingDay,
    Employee,
    Pod,
    Process,
    Roster,
    RosterConflict,
)


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    """Provide an isolated PostgreSQL session that rolls back all changes."""
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


def test_seed_is_idempotent_and_populates_expected_counts(db_session: Session) -> None:
    """Running seed_all twice populates expected master data without duplicates."""
    first_counts = seed_all(db_session)
    second_counts = seed_all(db_session)

    assert first_counts == second_counts
    assert first_counts["pods"] == 3
    assert first_counts["brands"] == 10
    assert first_counts["employees"] >= 30

    total_employees = db_session.scalar(select(func.count(Employee.id)))
    assert total_employees is not None and total_employees >= 32

    single_resource_count = db_session.scalar(
        select(func.count(Brand.id)).where(Brand.resource_mode == "SINGLE_RESOURCE")
    )
    multi_resource_count = db_session.scalar(
        select(func.count(Brand.id)).where(Brand.resource_mode == "MULTI_RESOURCE")
    )
    assert single_resource_count is not None and single_resource_count >= 8
    assert multi_resource_count is not None and multi_resource_count >= 2


def test_seeded_relationships_and_cross_brand_flags(db_session: Session) -> None:
    """Verify pod-brand, brand-process, and employee skill relationships."""
    seed_all(db_session)

    orbit = db_session.scalar(select(Brand).where(Brand.code == "BRD-ORBIT"))
    assert orbit is not None
    assert orbit.pod.code == "POD-ALPHA"
    assert len(orbit.brand_processes) >= 2

    cross_brand_enabled = db_session.scalar(
        select(func.count(Employee.id)).where(
            Employee.allow_cross_brand_same_day.is_(True)
        )
    )
    cross_brand_disabled = db_session.scalar(
        select(func.count(Employee.id)).where(
            Employee.allow_cross_brand_same_day.is_(False)
        )
    )
    assert cross_brand_enabled is not None and cross_brand_enabled >= 5
    assert cross_brand_disabled is not None and cross_brand_disabled >= 25


def test_operating_day_min_max_override_check_constraint(db_session: Session) -> None:
    """Database rejects max_staff_override < min_staff_override."""
    seed_all(db_session)
    bp = db_session.scalar(select(BrandProcess).limit(1))
    assert bp is not None

    # Remove existing Monday row in this rolled-back transaction to test invalid insert
    existing = db_session.scalar(
        select(BrandProcessOperatingDay).where(
            BrandProcessOperatingDay.brand_process_id == bp.id,
            BrandProcessOperatingDay.day_of_week == 0,
        )
    )
    if existing is not None:
        db_session.delete(existing)
        db_session.flush()

    invalid_day = BrandProcessOperatingDay(
        brand_process_id=bp.id,
        day_of_week=0,
        is_operating=True,
        min_staff_override=3,
        max_staff_override=1,
    )
    db_session.add(invalid_day)
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_partial_unique_index_only_one_published_roster_per_month(
    db_session: Session,
) -> None:
    """Database allows multiple DRAFTs for a month but at most one PUBLISHED roster."""
    r1 = Roster(year=2099, month=11, version=1, status="PUBLISHED")
    r2 = Roster(year=2099, month=11, version=2, status="DRAFT")
    db_session.add_all([r1, r2])
    db_session.flush()

    r3 = Roster(year=2099, month=11, version=3, status="PUBLISHED")
    db_session.add(r3)
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_roster_conflict_allows_nullable_brand_id(db_session: Session) -> None:
    """Employee-level roster conflicts can be saved with brand_id=None."""
    seed_all(db_session)
    emp = db_session.scalar(select(Employee).limit(1))
    assert emp is not None

    roster = Roster(year=2026, month=12, version=1, status="DRAFT")
    db_session.add(roster)
    db_session.flush()

    conflict = RosterConflict(
        roster_id=roster.id,
        conflict_date=date(2026, 12, 5),
        brand_id=None,
        brand_process_id=None,
        employee_id=emp.id,
        conflict_type="LEAVE_CONFLICT",
        severity="ERROR",
        reason="Employee is on approved leave.",
    )
    db_session.add(conflict)
    db_session.flush()
    assert conflict.id is not None
    assert conflict.brand_id is None


def test_brand_restrict_delete_when_pod_has_brands(db_session: Session) -> None:
    """Deleting a Pod with active Brands raises IntegrityError (ON DELETE RESTRICT)."""
    seed_all(db_session)
    pod = db_session.scalar(select(Pod).where(Pod.code == "POD-ALPHA"))
    assert pod is not None

    db_session.delete(pod)
    with pytest.raises(IntegrityError):
        db_session.flush()
