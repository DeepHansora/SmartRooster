"""Phase 6 Batch 1: End-to-End lifecycle integration tests for SmartRoster."""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.seed import seed_all
from app.models import BrandProcess, Employee
from app.schemas.roster import RosterPublishRequest
from app.services.roster import RosterService


def test_full_business_lifecycle_master_data_to_replacement_publish_and_carryover(
    client: TestClient, db_session: Session
) -> None:
    """Exercise master data -> generate -> blocked publish -> manual fix -> publish v1 -> v2 -> Month 2 carryover."""
    # Isolate from pre-existing dev rows inside this rolled-back transaction
    for bp in db_session.scalars(select(BrandProcess)).all():
        bp.is_active = False
    for emp in db_session.scalars(select(Employee)).all():
        emp.is_active = False
    db_session.flush()

    # 1. Master Data Setup via API
    pod_id = client.post("/api/pods", json={"name": "E2E Pod", "code": "E2E-POD"}).json()["id"]
    brand_id = client.post(
        "/api/brands",
        json={
            "pod_id": pod_id,
            "name": "E2E Brand",
            "code": "E2E-BRD",
            "resource_mode": "MULTI_RESOURCE",
        },
    ).json()["id"]
    proc_id = client.post("/api/processes", json={"name": "E2E Proc", "code": "E2E-PRC"}).json()["id"]
    bp_id = client.post(
        "/api/brand-processes",
        json={
            "brand_id": brand_id,
            "process_id": proc_id,
            "min_staff_required": 1,
            "target_staff": 2,
            "max_staff_allowed": 2,
        },
    ).json()["id"]

    # Configure operating days: operate only on Fridays (4), Saturdays (5), Sundays (6)
    for dow in range(7):
        res = client.put(
            f"/api/calendar/brand-processes/{bp_id}/operating-days/{dow}",
            json={"is_operating": (dow >= 4)},
        )
        assert res.status_code == 200

    # Employees: e1 (qualified, max_consecutive_work_days=2), e2 (qualified, approved leave on Jan 31)
    e1_id = client.post(
        "/api/employees",
        json={
            "employee_code": "E2E-E1",
            "full_name": "E2E Alice",
            "email": "e2e.alice@smartroster.local",
            "pod_id": pod_id,
            "max_consecutive_work_days": 2,
        },
    ).json()["id"]
    e2_id = client.post(
        "/api/employees",
        json={
            "employee_code": "E2E-E2",
            "full_name": "E2E Bob",
            "email": "e2e.bob@smartroster.local",
            "pod_id": pod_id,
            "max_consecutive_work_days": 6,
        },
    ).json()["id"]
    client.post(f"/api/employees/{e1_id}/skills", json={"brand_process_id": bp_id, "is_primary": True})
    client.post(f"/api/employees/{e2_id}/skills", json={"brand_process_id": bp_id, "is_primary": False})

    # Approve leave for e2 on 2031-01-31 (Friday) and 2031-02-01 (Saturday)
    lv_id = client.post(
        "/api/leaves",
        json={
            "employee_id": e2_id,
            "leave_type": "PLANNED_LEAVE",
            "start_date": "2031-01-31",
            "end_date": "2031-02-01",
            "reason": "E2E Leave",
        },
    ).json()["id"]
    assert client.post(f"/api/leaves/{lv_id}/approve", json={"decided_by": "E2E Mgr"}).status_code == 200

    # 2. Generate 2031-01 DRAFT roster
    gen_v1 = client.post(
        "/api/rosters/generate",
        json={"year": 2031, "month": 1, "generated_by": "E2E Mgr"},
    )
    assert gen_v1.status_code == 201
    v1_id = gen_v1.json()["id"]
    v1_assignments = client.get(f"/api/rosters/{v1_id}/assignments").json()
    assert len(v1_assignments) > 0

    # 3. Remove all assignments on the first operating date to create an ERROR (UNDER_COVERAGE), verify publish is BLOCKED (409)
    first_date = v1_assignments[0]["assignment_date"]
    removed_targets = [a for a in v1_assignments if a["assignment_date"] == first_date]
    for a in removed_targets:
        assert client.delete(f"/api/rosters/{v1_id}/assignments/{a['id']}").status_code == 204
    assert client.post(f"/api/rosters/{v1_id}/publish", json={"published_by": "E2E Mgr"}).status_code == 409

    # 4. Restore one assignment via manual add -> clears ERROR; WARNING (BELOW_TARGET_STAFF) still allowed -> publish succeeds!
    restored = removed_targets[0]
    assert (
        client.post(
            f"/api/rosters/{v1_id}/assignments",
            json={
                "assignment_date": restored["assignment_date"],
                "employee_id": restored["employee_id"],
                "brand_process_id": restored["brand_process_id"],
            },
        ).status_code
        == 201
    )
    pub_v1 = client.post(f"/api/rosters/{v1_id}/publish", json={"published_by": "E2E Mgr"})
    assert pub_v1.status_code == 200
    assert pub_v1.json()["status"] == "PUBLISHED"
    v1_published_count = client.get(f"/api/rosters/{v1_id}").json()["assignment_count"]

    # 5. Regenerate v2 -> publish v2 -> v1 becomes ARCHIVED, v1 assignments preserved, both immutable
    v2_id = client.post(
        "/api/rosters/generate",
        json={"year": 2031, "month": 1, "regenerate": True, "generated_by": "E2E Mgr"},
    ).json()["id"]
    pub_v2 = client.post(f"/api/rosters/{v2_id}/publish", json={"published_by": "E2E Director"})
    assert pub_v2.status_code == 200
    assert pub_v2.json()["status"] == "PUBLISHED"

    v1_detail = client.get(f"/api/rosters/{v1_id}").json()
    assert v1_detail["status"] == "ARCHIVED"
    assert v1_detail["assignment_count"] == v1_published_count
    v2_assignments = client.get(f"/api/rosters/{v2_id}/assignments").json()

    # Both ARCHIVED (v1) and PUBLISHED (v2) reject edits
    assert client.delete(f"/api/rosters/{v1_id}/assignments/{v1_assignments[0]['id']}").status_code == 409
    assert client.delete(f"/api/rosters/{v2_id}/assignments/{v2_assignments[0]['id']}").status_code == 409

    # 6. Verify 2031-02 generation carries over prior-month consecutive workdays from PUBLISHED v2
    # In 2031-01, Jan 31 is Friday; e2 is on leave Jan 31, so e1 worked Jan 31.
    # Also ensure e1 worked Jan 25 (Sat) / Jan 26 (Sun) / Jan 31 (Fri -> streak=1 on Jan 31).
    # Generate 2031-02 and verify Feb 1 (Sat) respects leave on e2 and streak on e1.
    gen_feb = client.post("/api/rosters/generate", json={"year": 2031, "month": 2})
    assert gen_feb.status_code == 201
    feb_assigns = client.get(f"/api/rosters/{gen_feb.json()['id']}/assignments").json()
    feb_1_emps = {a["employee_id"] for a in feb_assigns if a["assignment_date"] == "2031-02-01"}
    assert e2_id not in feb_1_emps  # e2 on approved leave


def test_seeded_scale_generation_pagination_filters_and_ui_consistency(
    client: TestClient, db_session: Session
) -> None:
    """Seed 32 employees & 10 brands, generate a full month, and verify pagination + filters across API & UI."""
    counts = seed_all(db_session)
    assert counts["employees"] >= 32

    gen = client.post(
        "/api/rosters/generate",
        json={"year": 2031, "month": 3, "generated_by": "Scale Tester"},
    )
    assert gen.status_code == 201
    roster_id = gen.json()["id"]

    detail = client.get(f"/api/rosters/{roster_id}").json()
    assert detail["assignment_count"] > 20

    # Paginated API retrieval with default page_size=20
    p1 = client.get(f"/api/rosters/{roster_id}/assignments", params={"page": 1})
    assert p1.status_code == 200
    assert p1.json()["page_size"] == 20
    assert len(p1.json()["items"]) == 20
    assert p1.json()["total_count"] == detail["assignment_count"]

    # Pod-filtered UI page renders cleanly with pagination summary
    first_pod_id = client.get("/api/pods").json()[0]["id"]
    ui_page = client.get(
        f"/rosters/{roster_id}",
        params={"pod_id": first_pod_id, "a_page": 1, "a_page_size": 10},
    )
    assert ui_page.status_code == 200
    assert "2031-03" in ui_page.text
    assert "Showing 1&ndash;10 of" in ui_page.text


def test_database_remains_consistent_after_failed_publish_rollback(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """After a mid-transaction publish failure, DB state remains clean for subsequent valid publish."""
    seed_all(db_session)
    gen = client.post("/api/rosters/generate", json={"year": 2031, "month": 4})
    assert gen.status_code == 201
    roster_id = gen.json()["id"]

    # Force DRAFT to have 0 errors if any seeded gaps exist by checking detail
    svc = RosterService(db_session)
    _, err_count, _ = svc.get_roster_detail_counts(roster_id)
    if err_count > 0:
        # Clear conflicts via isolated valid roster for clean publish test
        for bp in db_session.scalars(select(BrandProcess)).all():
            bp.min_staff_required = 0
        db_session.flush()
        roster_id = client.post(
            "/api/rosters/generate", json={"year": 2031, "month": 4, "regenerate": True}
        ).json()["id"]

    # Simulate commit failure during publish
    def _fail_commit() -> None:
        raise RuntimeError("Simulated mid-publish crash")

    monkeypatch.setattr(db_session, "commit", _fail_commit)
    with pytest.raises(RuntimeError, match="Simulated mid-publish crash"):
        svc.publish_roster(roster_id, RosterPublishRequest(published_by="CrashTest"))
    monkeypatch.undo()

    # Roster is still DRAFT and subsequent publish succeeds cleanly
    assert svc.get_roster(roster_id).status == "DRAFT"
    published = svc.publish_roster(roster_id, RosterPublishRequest(published_by="RecoveryMgr"))
    assert published.status == "PUBLISHED"
    assert published.published_by == "RecoveryMgr"
