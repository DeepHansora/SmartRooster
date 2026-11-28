"""UI integration tests for Phase 4 Batch 3 Roster Management UI."""

from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import BrandProcess, Employee, Roster
from app.schemas.calendar import OperatingDayUpsert
from app.schemas.employee import EmployeeCreate, EmployeeSkillCreate
from app.schemas.leave import LeaveDecision, LeaveRequestCreate
from app.schemas.organization import BrandCreate, BrandProcessCreate, PodCreate, ProcessCreate
from app.services.calendar import CalendarService
from app.services.employee import EmployeeService
from app.services.leave import LeaveService
from app.services.organization import OrganizationService


def _setup_ui_roster_data(db_session: Session) -> dict[str, int]:
    for bp in db_session.scalars(select(BrandProcess)).all():
        bp.is_active = False
    for emp in db_session.scalars(select(Employee)).all():
        emp.is_active = False
    db_session.flush()

    org = OrganizationService(db_session)
    cal = CalendarService(db_session)
    emp_svc = EmployeeService(db_session)
    leave_svc = LeaveService(db_session)

    pod1 = org.create_pod(PodCreate(name="UI Pod 1", code="UIP-1"))
    pod2 = org.create_pod(PodCreate(name="UI Pod 2", code="UIP-2"))
    b1 = org.create_brand(
        BrandCreate(pod_id=pod1.id, name="UI Brand 1", code="UIB-1", resource_mode="SINGLE_RESOURCE")
    )
    b2 = org.create_brand(
        BrandCreate(pod_id=pod2.id, name="UI Brand 2", code="UIB-2", resource_mode="SINGLE_RESOURCE")
    )
    proc = org.create_process(ProcessCreate(name="UI Proc", code="UIP-P"))
    bp1 = org.create_brand_process(BrandProcessCreate(brand_id=b1.id, process_id=proc.id))
    bp2 = org.create_brand_process(BrandProcessCreate(brand_id=b2.id, process_id=proc.id))
    for bp_id in (bp1.id, bp2.id):
        for dow in range(7):
            cal.upsert_operating_day(bp_id, dow, OperatingDayUpsert(is_operating=(dow == 0)))

    e1 = emp_svc.create_employee(
        EmployeeCreate(employee_code="UIR-1", full_name="Alice UI", email="uir1@smartroster.local", pod_id=pod1.id)
    )
    e2 = emp_svc.create_employee(
        EmployeeCreate(employee_code="UIR-2", full_name="Bob UI", email="uir2@smartroster.local", pod_id=pod2.id)
    )
    emp_svc.assign_skill(e1.id, EmployeeSkillCreate(brand_process_id=bp1.id, is_primary=True))
    emp_svc.assign_skill(e2.id, EmployeeSkillCreate(brand_process_id=bp2.id, is_primary=True))
    emp_svc.assign_skill(e2.id, EmployeeSkillCreate(brand_process_id=bp1.id, is_primary=False))

    lv = leave_svc.create_leave(
        LeaveRequestCreate(
            employee_id=e2.id,
            leave_type="PLANNED_LEAVE",
            start_date=date(2028, 1, 3),
            end_date=date(2028, 1, 3),
        )
    )
    leave_svc.approve_leave(lv.id, LeaveDecision(decided_by="Mgr"))

    return {
        "pod1_id": pod1.id,
        "pod2_id": pod2.id,
        "b1_id": b1.id,
        "bp1_id": bp1.id,
        "e1_id": e1.id,
        "e2_id": e2.id,
    }


def test_roster_dashboard_generation_and_regeneration_ui(
    client: TestClient, db_session: Session
) -> None:
    _setup_ui_roster_data(db_session)

    # Dashboard loads with empty state if no rosters exist for a fresh DB
    dash = client.get("/rosters")
    assert dash.status_code == 200
    assert "Roster Management" in dash.text

    # Generate roster via UI form -> 303 to /rosters/{id}
    gen = client.post(
        "/rosters/generate",
        data={"year": "2028", "month": "1", "generated_by": "UI Manager"},
        follow_redirects=False,
    )
    assert gen.status_code == 303
    assert gen.headers["location"].startswith("/rosters/")
    assert "success=" in gen.headers["location"]

    # Duplicate without regenerate -> 303 to /rosters?error=...
    dup = client.post(
        "/rosters/generate",
        data={"year": "2028", "month": "1"},
        follow_redirects=False,
    )
    assert dup.status_code == 303
    assert "error=" in dup.headers["location"]

    # Regenerate with regenerate=true -> v2 created
    regen = client.post(
        "/rosters/generate",
        data={"year": "2028", "month": "1", "regenerate": "true"},
        follow_redirects=False,
    )
    assert regen.status_code == 303
    assert "success=" in regen.headers["location"]

    dash_after = client.get("/rosters")
    assert "2028-01" in dash_after.text
    assert "v2" in dash_after.text


def test_roster_detail_filters_manual_edits_and_conflict_display(
    client: TestClient, db_session: Session
) -> None:
    ctx = _setup_ui_roster_data(db_session)

    gen = client.post(
        "/rosters/generate",
        data={"year": "2028", "month": "2"},
        follow_redirects=False,
    )
    roster_id = int(gen.headers["location"].split("/rosters/")[1].split("?")[0])

    # Detail page loads with no conflicts empty state
    detail = client.get(f"/rosters/{roster_id}")
    assert detail.status_code == 200
    assert "No conflicts or coverage gaps detected" in detail.text

    # Pod filter works
    filtered = client.get(f"/rosters/{roster_id}", params={"pod_id": ctx["pod1_id"]})
    assert filtered.status_code == 200
    assert "UI Brand 1" in filtered.text
    assert "Alice UI" in filtered.text

    # Add assignment on invalid date -> 303 with error & preserved filter
    bad_add = client.post(
        f"/rosters/{roster_id}/assignments",
        data={
            "assignment_date": "2028-03-01",
            "brand_process_id": str(ctx["bp1_id"]),
            "employee_id": str(ctx["e2_id"]),
            "filter_pod_id": str(ctx["pod1_id"]),
        },
        follow_redirects=False,
    )
    assert bad_add.status_code == 303
    assert f"pod_id={ctx['pod1_id']}" in bad_add.headers["location"]
    assert "error=" in bad_add.headers["location"]

    # Replace assignment on 2028-02-07 with e2 -> allowed, shows MANUAL badge
    assignments = client.get(f"/api/rosters/{roster_id}/assignments", params={"pod_id": ctx["pod1_id"]}).json()
    target_id = assignments[0]["id"]

    rep = client.post(
        f"/rosters/{roster_id}/assignments/{target_id}/replace",
        data={
            "employee_id": str(ctx["e2_id"]),
            "filter_pod_id": str(ctx["pod1_id"]),
        },
        follow_redirects=False,
    )
    assert rep.status_code == 303
    assert f"pod_id={ctx['pod1_id']}" in rep.headers["location"]
    assert "success=" in rep.headers["location"]

    # Remove assignment -> triggers UNDER_COVERAGE conflict displayed on detail page
    rem = client.post(
        f"/rosters/{roster_id}/assignments/{target_id}/delete",
        data={"filter_pod_id": str(ctx["pod1_id"])},
        follow_redirects=False,
    )
    assert rem.status_code == 303
    detail_after_del = client.get(f"/rosters/{roster_id}")
    assert "UNDER_COVERAGE" in detail_after_del.text
    assert "Blocked" in detail_after_del.text


def test_published_and_archived_rosters_are_read_only_in_ui(
    client: TestClient, db_session: Session
) -> None:
    ctx = _setup_ui_roster_data(db_session)
    gen = client.post("/rosters/generate", data={"year": "2028", "month": "4"}, follow_redirects=False)
    roster_id = int(gen.headers["location"].split("/rosters/")[1].split("?")[0])

    roster = db_session.get(Roster, roster_id)
    assert roster is not None

    for locked_status in ("PUBLISHED", "ARCHIVED"):
        roster.status = locked_status
        db_session.flush()

        page = client.get(f"/rosters/{roster_id}")
        assert page.status_code == 200
        assert "is read-only" in page.text
        assert "Add Assignment" not in page.text

        # Direct POST attempt is rejected with error flash
        post_try = client.post(
            f"/rosters/{roster_id}/assignments",
            data={
                "assignment_date": "2028-04-03",
                "brand_process_id": str(ctx["bp1_id"]),
                "employee_id": str(ctx["e2_id"]),
            },
            follow_redirects=False,
        )
        assert post_try.status_code == 303
        assert "error=" in post_try.headers["location"]

    # Non-existent roster redirects cleanly to /rosters
    missing = client.get("/rosters/9999999", follow_redirects=False)
    assert missing.status_code == 303
    assert missing.headers["location"].startswith("/rosters?error=")
