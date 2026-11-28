"""Integration and API tests for Phase 4 Batch 1 Monthly Roster Generation."""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.seed import seed_all
from app.engine.validator import ConflictItem, ValidationEngine, ValidationResult
from app.models import (
    Brand,
    BrandProcess,
    Employee,
    Roster,
    RosterAssignment,
    RosterConflict,
)
from app.schemas.calendar import HolidayPolicyUpsert, OperatingDayUpsert, PublicHolidayCreate
from app.schemas.employee import EmployeeCreate, EmployeeSkillCreate, WeeklyOffCreate
from app.schemas.leave import LeaveDecision, LeaveRequestCreate
from app.schemas.organization import BrandCreate, BrandProcessCreate, PodCreate, ProcessCreate
from app.schemas.roster import RosterGenerateRequest
from app.services.calendar import CalendarService
from app.services.employee import EmployeeService
from app.services.exceptions import BusinessRuleError
from app.services.leave import LeaveService
from app.services.organization import OrganizationService
from app.services.roster import RosterService


def test_monthly_generation_retrieval_duplicate_and_regeneration_api(
    client: TestClient, db_session: Session
) -> None:
    seed_all(db_session)

    # 1. Generate 2027-02 (clean month not in prior rosters)
    res = client.post(
        "/api/rosters/generate",
        json={
            "year": 2027,
            "month": 2,
            "generated_by": "Ops Manager",
            "notes": "Initial Feb 2027 draft",
        },
    )
    assert res.status_code == 201
    v1 = res.json()
    assert v1["year"] == 2027
    assert v1["month"] == 2
    assert v1["version"] == 1
    assert v1["status"] == "DRAFT"
    assert v1["parent_roster_id"] is None

    # 2. Retrieve detail, assignments, and conflicts
    detail = client.get(f"/api/rosters/{v1['id']}")
    assert detail.status_code == 200
    assert detail.json()["assignment_count"] > 0

    assignments = client.get(f"/api/rosters/{v1['id']}/assignments")
    assert assignments.status_code == 200
    assert all(a["assignment_source"] == "AUTO" for a in assignments.json())

    # Filter assignments by pod_id
    first_pod_id = client.get("/api/pods").json()[0]["id"]
    pod_filtered = client.get(
        f"/api/rosters/{v1['id']}/assignments", params={"pod_id": first_pod_id}
    )
    assert pod_filtered.status_code == 200
    assert 0 < len(pod_filtered.json()) < len(assignments.json())

    # 3. Duplicate generation without regenerate=true -> 409
    dup = client.post(
        "/api/rosters/generate",
        json={"year": 2027, "month": 2},
    )
    assert dup.status_code == 409

    # 4. Intentional regeneration -> version 2 DRAFT, v1 preserved
    regen = client.post(
        "/api/rosters/generate",
        json={"year": 2027, "month": 2, "regenerate": True, "generated_by": "Ops Manager"},
    )
    assert regen.status_code == 201
    v2 = regen.json()
    assert v2["version"] == 2
    assert v2["status"] == "DRAFT"
    assert v2["parent_roster_id"] == v1["id"]

    listed = client.get("/api/rosters", params={"year": 2027, "month": 2})
    assert listed.status_code == 200
    assert len(listed.json()) == 2


def test_invalid_month_and_empty_or_incomplete_configuration(
    client: TestClient, db_session: Session
) -> None:
    # Invalid month -> 422
    bad_month = client.post("/api/rosters/generate", json={"year": 2027, "month": 13})
    assert bad_month.status_code == 422

    # Deactivate all brand-processes in this rolled-back transaction -> 400
    for bp in db_session.scalars(select(BrandProcess)).all():
        bp.is_active = False
    db_session.flush()

    empty_res = client.post("/api/rosters/generate", json={"year": 2027, "month": 3})
    assert empty_res.status_code == 400

    # Re-enable one brand-process, deactivate all employees -> generates DRAFT with blocking conflicts
    bp = db_session.scalar(select(BrandProcess).limit(1))
    if bp is None:
        org = OrganizationService(db_session)
        pod = org.create_pod(PodCreate(name="Inc Pod", code="INC-POD"))
        brand = org.create_brand(
            BrandCreate(pod_id=pod.id, name="Inc Brand", code="INC-BRD", resource_mode="SINGLE_RESOURCE")
        )
        proc = org.create_process(ProcessCreate(name="Inc Proc", code="INC-PRC"))
        bp = org.create_brand_process(BrandProcessCreate(brand_id=brand.id, process_id=proc.id))
    else:
        bp.is_active = True
    for emp in db_session.scalars(select(Employee)).all():
        emp.is_active = False
    db_session.flush()

    incomplete = client.post("/api/rosters/generate", json={"year": 2027, "month": 3})
    assert incomplete.status_code == 201
    roster_data = incomplete.json()
    assert roster_data["has_blocking_conflicts"] is True

    conflicts = client.get(f"/api/rosters/{roster_data['id']}/conflicts", params={"severity": "ERROR"})
    assert conflicts.status_code == 200
    assert any(c["conflict_type"] == "UNDER_COVERAGE" for c in conflicts.json())


def test_db_conversion_holiday_precedence_leave_and_prior_month_carryover(
    db_session: Session,
) -> None:
    # Isolate by deactivating existing seeded records in this rolled-back transaction
    for bp in db_session.scalars(select(BrandProcess)).all():
        bp.is_active = False
    for emp in db_session.scalars(select(Employee)).all():
        emp.is_active = False
    db_session.flush()

    org = OrganizationService(db_session)
    cal = CalendarService(db_session)
    emp_svc = EmployeeService(db_session)
    leave_svc = LeaveService(db_session)
    roster_svc = RosterService(db_session)

    pod = org.create_pod(PodCreate(name="Conv Pod", code="CNV-POD"))
    brand = org.create_brand(
        BrandCreate(pod_id=pod.id, name="Conv Brand", code="CNV-BRD", resource_mode="SINGLE_RESOURCE")
    )
    proc = org.create_process(ProcessCreate(name="Conv Proc", code="CNV-PRC"))
    bp = org.create_brand_process(
        BrandProcessCreate(brand_id=brand.id, process_id=proc.id, min_staff_required=1, max_staff_allowed=1)
    )
    # Only operate on Mondays (0) and Sundays (6)
    for dow in range(7):
        cal.upsert_operating_day(bp.id, dow, OperatingDayUpsert(is_operating=(dow in (0, 6))))

    # Public holiday on 2027-08-02 (Monday): brand OPEN_NORMAL, overridden by process CLOSED
    h = cal.create_holiday(PublicHolidayCreate(holiday_date=date(2027, 8, 2), name="Conv Holiday"))
    cal.upsert_brand_holiday_policy(brand.id, h.id, HolidayPolicyUpsert(policy_type="OPEN_NORMAL"))
    cal.upsert_bp_holiday_policy(bp.id, h.id, HolidayPolicyUpsert(policy_type="CLOSED"))

    emp = emp_svc.create_employee(
        EmployeeCreate(
            employee_code="CNV-EMP-1",
            full_name="Conv Worker",
            email="conv.worker@smartroster.local",
            pod_id=pod.id,
            max_consecutive_work_days=2,
        )
    )
    emp_svc.assign_skill(emp.id, EmployeeSkillCreate(brand_process_id=bp.id, is_primary=True))
    # Approved leave on 2027-08-09 (Monday)
    lv = leave_svc.create_leave(
        LeaveRequestCreate(
            employee_id=emp.id,
            leave_type="PLANNED_LEAVE",
            start_date=date(2027, 8, 9),
            end_date=date(2027, 8, 9),
        )
    )
    leave_svc.approve_leave(lv.id, LeaveDecision(decided_by="Mgr"))

    # Create prior-month (2027-07) PUBLISHED roster with trailing 2-day streak (Jul 30, Jul 31)
    prior_roster = Roster(year=2027, month=7, version=1, status="PUBLISHED")
    db_session.add(prior_roster)
    db_session.flush()
    db_session.add_all(
        [
            RosterAssignment(
                roster_id=prior_roster.id,
                assignment_date=date(2027, 7, 30),
                employee_id=emp.id,
                brand_process_id=bp.id,
                assignment_source="AUTO",
            ),
            RosterAssignment(
                roster_id=prior_roster.id,
                assignment_date=date(2027, 7, 31),
                employee_id=emp.id,
                brand_process_id=bp.id,
                assignment_source="AUTO",
            ),
        ]
    )
    db_session.flush()

    aug_roster = roster_svc.generate_monthly_roster(
        RosterGenerateRequest(year=2027, month=8, generated_by="Tester")
    )
    aug_assignments = roster_svc.list_assignments(aug_roster.id)
    assigned_dates = {a.assignment_date for a in aug_assignments}

    # 2027-08-01 (Sunday): skipped because prior-month streak == 2 == max_consecutive_work_days
    assert date(2027, 8, 1) not in assigned_dates
    # 2027-08-02 (Monday): CLOSED by process holiday override -> no assignment & no UNDER_COVERAGE
    assert date(2027, 8, 2) not in assigned_dates
    # 2027-08-09 (Monday): APPROVED leave -> no assignment
    assert date(2027, 8, 9) not in assigned_dates
    # 2027-08-08 (Sunday): valid operating day -> assigned
    assert date(2027, 8, 8) in assigned_dates


def test_validator_is_called_independently_after_scheduling(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_all(db_session)
    calls: list[int] = []

    class SpyValidator(ValidationEngine):
        def validate(self, data, assignments):  # type: ignore[override]
            calls.append(len(assignments))
            return ValidationResult(
                year=data.year,
                month=data.month,
                conflicts=[
                    ConflictItem(
                        conflict_date=date(data.year, data.month, 1),
                        brand_id=None,
                        brand_process_id=None,
                        employee_id=None,
                        conflict_type="SPY_CHECK",
                        severity="WARNING",
                        reason="Independent validator invoked.",
                    )
                ],
            )

    svc = RosterService(db_session, validator=SpyValidator())
    roster = svc.generate_monthly_roster(RosterGenerateRequest(year=2027, month=4))
    assert len(calls) == 1
    conflicts = svc.list_conflicts(roster.id)
    assert len(conflicts) == 1
    assert conflicts[0].conflict_type == "SPY_CHECK"


def test_atomic_rollback_leaves_no_partial_roster_on_failure(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_all(db_session)
    svc = RosterService(db_session)

    def _fail_commit() -> None:
        raise RuntimeError("Simulated DB commit failure")

    monkeypatch.setattr(db_session, "commit", _fail_commit)
    with pytest.raises(RuntimeError, match="Simulated DB commit failure"):
        svc.generate_monthly_roster(RosterGenerateRequest(year=2027, month=5))

    assert db_session.scalar(
        select(func.count(Roster.id)).where(Roster.year == 2027, Roster.month == 5)
    ) == 0


def test_prior_month_streaks_only_use_published_roster(db_session: Session) -> None:
    org = OrganizationService(db_session)
    emp_svc = EmployeeService(db_session)
    roster_svc = RosterService(db_session)

    pod = org.create_pod(PodCreate(name="Streak Pod", code="STK-POD"))
    brand = org.create_brand(
        BrandCreate(pod_id=pod.id, name="Streak Brand", code="STK-BRD", resource_mode="SINGLE_RESOURCE")
    )
    proc = org.create_process(ProcessCreate(name="Streak Proc", code="STK-PRC"))
    bp = org.create_brand_process(BrandProcessCreate(brand_id=brand.id, process_id=proc.id))
    emp = emp_svc.create_employee(
        EmployeeCreate(
            employee_code="STK-EMP-1",
            full_name="Streak Worker",
            email="streak.worker@smartroster.local",
            pod_id=pod.id,
        )
    )

    # 1. No previous-month roster (2027-08) -> streak is {}
    assert roster_svc._compute_prior_month_streaks(2027, 9) == {}

    # 2. Draft-only previous-month roster (2027-08) -> ignored, streak is {}
    draft_aug = Roster(year=2027, month=8, version=1, status="DRAFT")
    db_session.add(draft_aug)
    db_session.flush()
    db_session.add(
        RosterAssignment(
            roster_id=draft_aug.id,
            assignment_date=date(2027, 8, 31),
            employee_id=emp.id,
            brand_process_id=bp.id,
            assignment_source="AUTO",
        )
    )
    db_session.flush()
    assert roster_svc._compute_prior_month_streaks(2027, 9) == {}

    # 3. Published previous-month roster (2027-08, v2) -> authoritative streak returned
    pub_aug = Roster(year=2027, month=8, version=2, status="PUBLISHED")
    db_session.add(pub_aug)
    db_session.flush()
    db_session.add_all(
        [
            RosterAssignment(
                roster_id=pub_aug.id,
                assignment_date=date(2027, 8, 30),
                employee_id=emp.id,
                brand_process_id=bp.id,
                assignment_source="AUTO",
            ),
            RosterAssignment(
                roster_id=pub_aug.id,
                assignment_date=date(2027, 8, 31),
                employee_id=emp.id,
                brand_process_id=bp.id,
                assignment_source="AUTO",
            ),
        ]
    )
    db_session.flush()
    assert roster_svc._compute_prior_month_streaks(2027, 9) == {emp.id: 2}

