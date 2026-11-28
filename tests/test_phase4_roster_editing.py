"""Integration and API tests for Phase 4 Batch 2 Manual Roster Editing & Revalidation."""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import BrandProcess, Employee, Roster, RosterAssignment
from app.schemas.calendar import OperatingDayUpsert
from app.schemas.employee import EmployeeCreate, EmployeeSkillCreate
from app.schemas.leave import LeaveDecision, LeaveRequestCreate
from app.schemas.organization import BrandCreate, BrandProcessCreate, PodCreate, ProcessCreate
from app.schemas.roster import RosterAssignmentCreate, RosterGenerateRequest
from app.services.calendar import CalendarService
from app.services.employee import EmployeeService
from app.services.leave import LeaveService
from app.services.organization import OrganizationService
from app.services.roster import RosterService


def _setup_isolated_roster_context(db_session: Session) -> dict[str, int]:
    """Deactivate existing records in this rolled-back tx and create a clean 1-brand setup."""
    for bp in db_session.scalars(select(BrandProcess)).all():
        bp.is_active = False
    for emp in db_session.scalars(select(Employee)).all():
        emp.is_active = False
    db_session.flush()

    org = OrganizationService(db_session)
    cal = CalendarService(db_session)
    emp_svc = EmployeeService(db_session)
    leave_svc = LeaveService(db_session)

    pod = org.create_pod(PodCreate(name="Edit Pod", code="EDT-POD"))
    brand = org.create_brand(
        BrandCreate(pod_id=pod.id, name="Edit Brand", code="EDT-BRD", resource_mode="SINGLE_RESOURCE")
    )
    proc = org.create_process(ProcessCreate(name="Edit Proc", code="EDT-PRC"))
    bp = org.create_brand_process(
        BrandProcessCreate(brand_id=brand.id, process_id=proc.id, min_staff_required=1, max_staff_allowed=1)
    )
    # Operate only on Mondays (dow == 0)
    for dow in range(7):
        cal.upsert_operating_day(bp.id, dow, OperatingDayUpsert(is_operating=(dow == 0)))

    e1 = emp_svc.create_employee(
        EmployeeCreate(employee_code="EDT-E1", full_name="Alice Edit", email="edt.e1@smartroster.local", pod_id=pod.id)
    )
    e2 = emp_svc.create_employee(
        EmployeeCreate(employee_code="EDT-E2", full_name="Bob Edit", email="edt.e2@smartroster.local", pod_id=pod.id)
    )
    e3_unqual = emp_svc.create_employee(
        EmployeeCreate(employee_code="EDT-E3", full_name="Carl Unqual", email="edt.e3@smartroster.local", pod_id=pod.id)
    )
    emp_svc.assign_skill(e1.id, EmployeeSkillCreate(brand_process_id=bp.id, is_primary=True))
    emp_svc.assign_skill(e2.id, EmployeeSkillCreate(brand_process_id=bp.id, is_primary=False))

    # Give e2 approved leave on 2027-09-06 (Monday)
    lv = leave_svc.create_leave(
        LeaveRequestCreate(
            employee_id=e2.id,
            leave_type="PLANNED_LEAVE",
            start_date=date(2027, 9, 6),
            end_date=date(2027, 9, 6),
        )
    )
    leave_svc.approve_leave(lv.id, LeaveDecision(decided_by="Mgr"))

    return {"bp_id": bp.id, "e1_id": e1.id, "e2_id": e2.id, "e3_id": e3_unqual.id}


def test_add_replace_remove_and_revalidation_clears_conflicts(
    client: TestClient, db_session: Session
) -> None:
    ctx = _setup_isolated_roster_context(db_session)

    # Generate clean Sept 2027 roster (Mondays: 6, 13, 20, 27)
    gen = client.post("/api/rosters/generate", json={"year": 2027, "month": 9})
    assert gen.status_code == 201
    roster_id = gen.json()["id"]
    assert gen.json()["has_blocking_conflicts"] is False

    assignments = client.get(f"/api/rosters/{roster_id}/assignments").json()
    assert len(assignments) == 4
    sep_6_id = next(a["id"] for a in assignments if a["assignment_date"] == "2027-09-06")

    # 1. Replace e1 with e2 (who has APPROVED leave on Sep 6) -> allowed on DRAFT, flags LEAVE_CONFLICT!
    rep_bad = client.patch(
        f"/api/rosters/{roster_id}/assignments/{sep_6_id}",
        json={"employee_id": ctx["e2_id"], "notes": "Manual swap to Bob"},
    )
    assert rep_bad.status_code == 200
    assert rep_bad.json()["assignment_source"] == "MANUAL"

    detail_bad = client.get(f"/api/rosters/{roster_id}").json()
    assert detail_bad["has_blocking_conflicts"] is True
    assert detail_bad["error_count"] >= 1
    conflicts = client.get(f"/api/rosters/{roster_id}/conflicts", params={"severity": "ERROR"}).json()
    assert any(c["conflict_type"] == "LEAVE_CONFLICT" and c["conflict_date"] == "2027-09-06" for c in conflicts)

    # 2. Remove Sep 6 assignment -> LEAVE_CONFLICT replaced by UNDER_COVERAGE
    rem = client.delete(f"/api/rosters/{roster_id}/assignments/{sep_6_id}")
    assert rem.status_code == 204
    detail_gap = client.get(f"/api/rosters/{roster_id}").json()
    assert detail_gap["assignment_count"] == 3
    assert detail_gap["has_blocking_conflicts"] is True
    conflicts_gap = client.get(f"/api/rosters/{roster_id}/conflicts", params={"severity": "ERROR"}).json()
    assert not any(c["conflict_type"] == "LEAVE_CONFLICT" for c in conflicts_gap)
    assert any(c["conflict_type"] == "UNDER_COVERAGE" and c["conflict_date"] == "2027-09-06" for c in conflicts_gap)

    # 3. Add e1 back on Sep 6 -> clears UNDER_COVERAGE, has_blocking_conflicts=False
    add_ok = client.post(
        f"/api/rosters/{roster_id}/assignments",
        json={
            "assignment_date": "2027-09-06",
            "employee_id": ctx["e1_id"],
            "brand_process_id": ctx["bp_id"],
            "notes": "Restored Alice",
        },
    )
    assert add_ok.status_code == 201
    assert add_ok.json()["assignment_source"] == "MANUAL"

    detail_ok = client.get(f"/api/rosters/{roster_id}").json()
    assert detail_ok["assignment_count"] == 4
    assert detail_ok["error_count"] == 0
    assert detail_ok["has_blocking_conflicts"] is False


def test_duplicate_and_invalid_inputs_on_manual_edits(
    client: TestClient, db_session: Session
) -> None:
    ctx = _setup_isolated_roster_context(db_session)
    roster_id = client.post("/api/rosters/generate", json={"year": 2027, "month": 10}).json()["id"]

    # Duplicate assignment on Oct 4 (Monday) -> 409
    dup = client.post(
        f"/api/rosters/{roster_id}/assignments",
        json={
            "assignment_date": "2027-10-04",
            "employee_id": ctx["e1_id"],
            "brand_process_id": ctx["bp_id"],
        },
    )
    assert dup.status_code == 409

    # Out-of-period date -> 400
    bad_date = client.post(
        f"/api/rosters/{roster_id}/assignments",
        json={
            "assignment_date": "2027-11-01",
            "employee_id": ctx["e2_id"],
            "brand_process_id": ctx["bp_id"],
        },
    )
    assert bad_date.status_code == 400

    # Invalid employee -> 404
    bad_emp = client.post(
        f"/api/rosters/{roster_id}/assignments",
        json={
            "assignment_date": "2027-10-04",
            "employee_id": 9999999,
            "brand_process_id": ctx["bp_id"],
        },
    )
    assert bad_emp.status_code == 404

    # Invalid brand_process -> 404
    bad_bp = client.post(
        f"/api/rosters/{roster_id}/assignments",
        json={
            "assignment_date": "2027-10-04",
            "employee_id": ctx["e2_id"],
            "brand_process_id": 9999999,
        },
    )
    assert bad_bp.status_code == 404


def test_published_and_archived_rosters_cannot_be_edited(
    client: TestClient, db_session: Session
) -> None:
    ctx = _setup_isolated_roster_context(db_session)
    roster_id = client.post("/api/rosters/generate", json={"year": 2027, "month": 11}).json()["id"]
    assignment_id = client.get(f"/api/rosters/{roster_id}/assignments").json()[0]["id"]

    roster = db_session.get(Roster, roster_id)
    assert roster is not None

    for locked_status in ("PUBLISHED", "ARCHIVED"):
        roster.status = locked_status
        db_session.flush()

        add_res = client.post(
            f"/api/rosters/{roster_id}/assignments",
            json={
                "assignment_date": "2027-11-01",
                "employee_id": ctx["e2_id"],
                "brand_process_id": ctx["bp_id"],
            },
        )
        assert add_res.status_code == 409

        rep_res = client.patch(
            f"/api/rosters/{roster_id}/assignments/{assignment_id}",
            json={"employee_id": ctx["e2_id"]},
        )
        assert rep_res.status_code == 409

        del_res = client.delete(f"/api/rosters/{roster_id}/assignments/{assignment_id}")
        assert del_res.status_code == 409


def test_manual_edit_rolls_back_atomically_on_failure(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = _setup_isolated_roster_context(db_session)
    svc = RosterService(db_session)
    roster = svc.generate_monthly_roster(RosterGenerateRequest(year=2027, month=12))
    initial_count = len(svc.list_assignments(roster.id))

    def _fail_commit() -> None:
        raise RuntimeError("Simulated commit failure on edit")

    monkeypatch.setattr(db_session, "commit", _fail_commit)
    with pytest.raises(RuntimeError, match="Simulated commit failure on edit"):
        svc.add_assignment(
            roster.id,
            RosterAssignmentCreate(
                assignment_date=date(2027, 12, 6),
                employee_id=ctx["e3_id"],
                brand_process_id=ctx["bp_id"],
            ),
        )

    assert len(svc.list_assignments(roster.id)) == initial_count
    assert svc.get_roster(roster.id).has_blocking_conflicts is False
