"""Integration, API, and UI tests for Phase 5 Roster Publishing & Approval."""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import BrandProcess, Employee, Roster
from app.schemas.calendar import OperatingDayUpsert
from app.schemas.employee import EmployeeCreate, EmployeePreferenceUpsert, EmployeeSkillCreate
from app.schemas.leave import LeaveDecision, LeaveRequestCreate
from app.schemas.organization import BrandCreate, BrandProcessCreate, PodCreate, ProcessCreate
from app.schemas.roster import RosterGenerateRequest, RosterPublishRequest
from app.services.calendar import CalendarService
from app.services.employee import EmployeeService
from app.services.exceptions import ConflictError
from app.services.leave import LeaveService
from app.services.organization import OrganizationService
from app.services.roster import RosterService


def _setup_publish_context(
    db_session: Session, *, target_staff: int | None = None
) -> dict[str, int]:
    for bp in db_session.scalars(select(BrandProcess)).all():
        bp.is_active = False
    for emp in db_session.scalars(select(Employee)).all():
        emp.is_active = False
    db_session.flush()

    org = OrganizationService(db_session)
    cal = CalendarService(db_session)
    emp_svc = EmployeeService(db_session)

    pod = org.create_pod(PodCreate(name="Pub Pod", code="PUB-POD"))
    brand = org.create_brand(
        BrandCreate(pod_id=pod.id, name="Pub Brand", code="PUB-BRD", resource_mode="SINGLE_RESOURCE")
    )
    proc = org.create_process(ProcessCreate(name="Pub Proc", code="PUB-PRC"))
    bp = org.create_brand_process(
        BrandProcessCreate(
            brand_id=brand.id,
            process_id=proc.id,
            min_staff_required=1,
            target_staff=target_staff,
            max_staff_allowed=target_staff or 1,
        )
    )
    for dow in range(7):
        cal.upsert_operating_day(bp.id, dow, OperatingDayUpsert(is_operating=(dow == 0)))

    e1 = emp_svc.create_employee(
        EmployeeCreate(employee_code="PUB-E1", full_name="Alice Pub", email="pub.e1@smartroster.local", pod_id=pod.id)
    )
    emp_svc.assign_skill(e1.id, EmployeeSkillCreate(brand_process_id=bp.id, is_primary=True))
    return {"bp_id": bp.id, "e1_id": e1.id}


def test_publish_valid_draft_and_reject_repeated_or_archived_publish(
    client: TestClient, db_session: Session
) -> None:
    _setup_publish_context(db_session)
    v1_id = client.post("/api/rosters/generate", json={"year": 2030, "month": 1}).json()["id"]

    # Publish v1
    pub1 = client.post(f"/api/rosters/{v1_id}/publish", json={"published_by": "Lead Mgr"})
    assert pub1.status_code == 200
    assert pub1.json()["status"] == "PUBLISHED"
    assert pub1.json()["published_by"] == "Lead Mgr"
    assert pub1.json()["published_at"] is not None

    # Repeated publish -> 409
    pub_again = client.post(f"/api/rosters/{v1_id}/publish", json={"published_by": "Lead Mgr"})
    assert pub_again.status_code == 409

    # Manual edit on published -> 409
    assignments = client.get(f"/api/rosters/{v1_id}/assignments").json()
    del_try = client.delete(f"/api/rosters/{v1_id}/assignments/{assignments[0]['id']}")
    assert del_try.status_code == 409

    # Regenerate v2 -> publish v2 -> v1 becomes ARCHIVED, v1 assignments preserved
    v2_id = client.post(
        "/api/rosters/generate", json={"year": 2030, "month": 1, "regenerate": True}
    ).json()["id"]
    pub2 = client.post(f"/api/rosters/{v2_id}/publish", json={"published_by": "Director"})
    assert pub2.status_code == 200
    assert pub2.json()["status"] == "PUBLISHED"
    assert pub2.json()["parent_roster_id"] == v1_id

    v1_after = client.get(f"/api/rosters/{v1_id}").json()
    assert v1_after["status"] == "ARCHIVED"
    assert v1_after["assignment_count"] == len(assignments)

    # Cannot publish ARCHIVED roster -> 409
    pub_archived = client.post(f"/api/rosters/{v1_id}/publish", json={"published_by": "Director"})
    assert pub_archived.status_code == 409


def test_publish_allows_warnings_but_blocks_errors_after_revalidation(
    client: TestClient, db_session: Session
) -> None:
    # target_staff=2 with only 1 employee -> BELOW_TARGET_STAFF (WARNING), 0 ERRORs
    ctx = _setup_publish_context(db_session, target_staff=2)
    emp_svc = EmployeeService(db_session)
    emp_svc.upsert_preference(ctx["e1_id"], EmployeePreferenceUpsert(preferred_off_day=0))

    # Generate 2030-02 (has WARNINGs only) -> publish succeeds!
    feb_id = client.post("/api/rosters/generate", json={"year": 2030, "month": 2}).json()["id"]
    feb_detail = client.get(f"/api/rosters/{feb_id}").json()
    assert feb_detail["error_count"] == 0
    assert feb_detail["warning_count"] > 0

    pub_warn = client.post(f"/api/rosters/{feb_id}/publish", json={"published_by": "Mgr"})
    assert pub_warn.status_code == 200
    assert pub_warn.json()["status"] == "PUBLISHED"

    # Generate 2030-03 cleanly, THEN approve leave on 2030-03-04 -> publish revalidates, saves ERROR, returns 409!
    mar_id = client.post("/api/rosters/generate", json={"year": 2030, "month": 3}).json()["id"]
    assert client.get(f"/api/rosters/{mar_id}").json()["error_count"] == 0

    leave_svc = LeaveService(db_session)
    lv = leave_svc.create_leave(
        LeaveRequestCreate(
            employee_id=ctx["e1_id"],
            leave_type="PLANNED_LEAVE",
            start_date=date(2030, 3, 4),
            end_date=date(2030, 3, 4),
        )
    )
    leave_svc.approve_leave(lv.id, LeaveDecision(decided_by="Mgr"))

    pub_blocked = client.post(f"/api/rosters/{mar_id}/publish", json={"published_by": "Mgr"})
    assert pub_blocked.status_code == 409
    assert "blocking ERROR" in pub_blocked.json()["detail"]

    mar_after = client.get(f"/api/rosters/{mar_id}").json()
    assert mar_after["status"] == "DRAFT"
    assert mar_after["has_blocking_conflicts"] is True
    assert mar_after["error_count"] >= 1


def test_publish_atomic_rollback_and_concurrent_conflict_handling(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _setup_publish_context(db_session)
    svc = RosterService(db_session)
    v1 = svc.generate_monthly_roster(RosterGenerateRequest(year=2030, month=4))
    svc.publish_roster(v1.id, RosterPublishRequest(published_by="Mgr1"))
    v2 = svc.generate_monthly_roster(RosterGenerateRequest(year=2030, month=4, regenerate=True))

    # 1. Commit failure rolls back both v1 archiving and v2 publishing
    def _fail_commit() -> None:
        raise RuntimeError("Simulated commit failure")

    monkeypatch.setattr(db_session, "commit", _fail_commit)
    with pytest.raises(RuntimeError, match="Simulated commit failure"):
        svc.publish_roster(v2.id, RosterPublishRequest(published_by="Mgr2"))
    monkeypatch.undo()

    assert svc.get_roster(v1.id).status == "PUBLISHED"
    assert svc.get_roster(v2.id).status == "DRAFT"

    # 2. IntegrityError from concurrent unique published index maps to ConflictError
    def _raise_integrity() -> None:
        raise IntegrityError("stmt", {}, Exception("uq_one_published_roster_per_period"))

    monkeypatch.setattr(db_session, "commit", _raise_integrity)
    with pytest.raises(ConflictError, match="concurrent publish conflict"):
        svc.publish_roster(v2.id, RosterPublishRequest(published_by="Mgr2"))


def test_publish_ui_workflow_version_history_and_blocked_state(
    client: TestClient, db_session: Session
) -> None:
    ctx = _setup_publish_context(db_session)
    gen = client.post("/rosters/generate", data={"year": "2030", "month": "5"}, follow_redirects=False)
    v1_id = int(gen.headers["location"].split("/rosters/")[1].split("?")[0])

    # Clean DRAFT shows Publish Roster button with confirmation
    detail_v1 = client.get(f"/rosters/{v1_id}")
    assert detail_v1.status_code == 200
    assert "Publish Roster" in detail_v1.text
    assert "Publishing this roster will make it read-only" in detail_v1.text

    # Publish via UI form -> 303 redirect with success and PUBLISHED read-only state
    pub_ui = client.post(
        f"/rosters/{v1_id}/publish",
        data={"published_by": "UI Approver"},
        follow_redirects=False,
    )
    assert pub_ui.status_code == 303
    assert "success=" in pub_ui.headers["location"]

    pub_page = client.get(f"/rosters/{v1_id}")
    assert "PUBLISHED" in pub_page.text
    assert "is read-only" in pub_page.text
    assert "UI Approver" in pub_page.text

    # Regenerate v2, remove an assignment to create ERROR -> Publish Blocked + Version History shown
    gen2 = client.post(
        "/rosters/generate",
        data={"year": "2030", "month": "5", "regenerate": "true"},
        follow_redirects=False,
    )
    v2_id = int(gen2.headers["location"].split("/rosters/")[1].split("?")[0])
    v2_assigns = client.get(f"/api/rosters/{v2_id}/assignments").json()
    client.post(f"/rosters/{v2_id}/assignments/{v2_assigns[0]['id']}/delete", follow_redirects=False)

    blocked_page = client.get(f"/rosters/{v2_id}")
    assert "Publish Blocked" in blocked_page.text
    assert "View Conflicts" in blocked_page.text
    assert "Version History (2030-05)" in blocked_page.text
    assert f'/rosters/{v1_id}' in blocked_page.text
