"""Tests for server-side pagination across SmartRoster APIs and UI."""

from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.seed import seed_all
from app.models import BrandProcess, Employee, Pod
from app.schemas.calendar import OperatingDayUpsert
from app.schemas.employee import EmployeeCreate, EmployeeSkillCreate
from app.schemas.organization import BrandCreate, BrandProcessCreate, PodCreate, ProcessCreate
from app.services.calendar import CalendarService
from app.services.employee import EmployeeService
from app.services.organization import OrganizationService


def test_api_pagination_backward_compatibility_and_metadata(
    client: TestClient, db_session: Session
) -> None:
    seed_all(db_session)

    # Omitted pagination params -> plain list (backward-compatible)
    legacy = client.get("/api/employees")
    assert legacy.status_code == 200
    assert isinstance(legacy.json(), list)
    assert len(legacy.json()) >= 32

    # Paginated request with default page_size=10
    p1 = client.get("/api/employees", params={"page": 1})
    assert p1.status_code == 200
    body1 = p1.json()
    assert body1["page"] == 1
    assert body1["page_size"] == 10
    assert body1["total_count"] >= 32
    assert body1["total_pages"] >= 4
    assert len(body1["items"]) == 10

    # Last page
    last_page = body1["total_pages"]
    plast = client.get("/api/employees", params={"page": last_page, "page_size": 10})
    assert plast.status_code == 200
    assert len(plast.json()["items"]) == body1["total_count"] - (last_page - 1) * 10

    # Page size 20 and 50
    p50 = client.get("/api/employees", params={"page": 1, "page_size": 50})
    assert p50.status_code == 200
    assert p50.json()["total_pages"] == 1
    assert len(p50.json()["items"]) == body1["total_count"]


def test_api_pagination_invalid_params_and_empty_results(
    client: TestClient, db_session: Session
) -> None:
    # Invalid page < 1 -> 422
    assert client.get("/api/pods", params={"page": 0}).status_code == 422
    # Invalid page_size > 50 -> 422
    assert client.get("/api/pods", params={"page": 1, "page_size": 100}).status_code == 422
    # Disallowed page_size (not in 10, 20, 50) -> 422
    assert client.get("/api/pods", params={"page": 1, "page_size": 15}).status_code == 422

    # Empty result set with pagination
    empty = client.get("/api/leaves", params={"employee_id": 9999999, "page": 1})
    assert empty.status_code == 200
    assert empty.json() == {
        "items": [],
        "total_count": 0,
        "page": 1,
        "page_size": 10,
        "total_pages": 0,
    }


def test_ui_master_data_pagination_filters_and_empty_state(
    client: TestClient, db_session: Session
) -> None:
    seed_all(db_session)

    # /employees defaults to 10/page and shows "Showing 1–10 of ..."
    emp_p1 = client.get("/employees")
    assert emp_p1.status_code == 200
    assert "Showing 1&ndash;10 of" in emp_p1.text

    # Page 2 preserves search/filter params
    emp_p2 = client.get("/employees", params={"page": 2, "page_size": 10, "active_only": "true"})
    assert emp_p2.status_code == 200
    assert "Showing 11&ndash;20 of" in emp_p2.text
    assert "active_only=true" in emp_p2.text

    # Empty search shows "Showing 0 of 0 records"
    emp_empty = client.get("/employees", params={"q": "NONEXISTENT_XYZ_999"})
    assert emp_empty.status_code == 200
    assert "Showing 0 of 0 records" in emp_empty.text

    # Out-of-range UI page clamps cleanly to last page
    emp_clamp = client.get("/employees", params={"page": 999, "page_size": 20})
    assert emp_clamp.status_code == 200
    assert "Showing 21&ndash;" in emp_clamp.text


def test_roster_detail_independent_pagination_and_edit_preservation(
    client: TestClient, db_session: Session
) -> None:
    # Create an isolated setup that generates >20 assignments and >20 conflicts
    for bp in db_session.scalars(select(BrandProcess)).all():
        bp.is_active = False
    for emp in db_session.scalars(select(Employee)).all():
        emp.is_active = False
    db_session.flush()

    org = OrganizationService(db_session)
    cal = CalendarService(db_session)
    emp_svc = EmployeeService(db_session)

    pod = org.create_pod(PodCreate(name="Pag Pod", code="PAG-POD"))
    brand = org.create_brand(
        BrandCreate(pod_id=pod.id, name="Pag Brand", code="PAG-BRD", resource_mode="MULTI_RESOURCE")
    )
    proc = org.create_process(ProcessCreate(name="Pag Proc", code="PAG-PRC"))
    # Require 2 staff every day of a 31-day month (Jan 2029), but provide only 1 employee
    # -> 31 assignments (>20) AND 31 UNDER_COVERAGE conflicts (>20)!
    bp = org.create_brand_process(
        BrandProcessCreate(brand_id=brand.id, process_id=proc.id, min_staff_required=2, max_staff_allowed=2)
    )
    for dow in range(7):
        cal.upsert_operating_day(bp.id, dow, OperatingDayUpsert(is_operating=True))

    e1 = emp_svc.create_employee(
        EmployeeCreate(
            employee_code="PAG-E1",
            full_name="Alice Pag",
            email="pag.e1@smartroster.local",
            pod_id=pod.id,
            max_consecutive_work_days=14,
        )
    )
    e2_unqual = emp_svc.create_employee(
        EmployeeCreate(
            employee_code="PAG-E2",
            full_name="Bob Pag",
            email="pag.e2@smartroster.local",
            pod_id=pod.id,
        )
    )
    emp_svc.assign_skill(e1.id, EmployeeSkillCreate(brand_process_id=bp.id, is_primary=True))

    gen = client.post("/api/rosters/generate", json={"year": 2029, "month": 1})
    assert gen.status_code == 201
    roster_id = gen.json()["id"]

    # API default page_size=20 for assignments and conflicts
    a_api = client.get(f"/api/rosters/{roster_id}/assignments", params={"page": 2})
    assert a_api.status_code == 200
    assert a_api.json()["page"] == 2
    assert a_api.json()["page_size"] == 20
    assert a_api.json()["total_count"] > 20

    c_api = client.get(f"/api/rosters/{roster_id}/conflicts", params={"page": 2})
    assert c_api.status_code == 200
    assert c_api.json()["page"] == 2
    assert c_api.json()["page_size"] == 20
    assert c_api.json()["total_count"] == 31
    assert len(c_api.json()["items"]) == 11

    # UI independent pagination: a_page=2, c_page=2, tab=conflicts
    detail_ui = client.get(
        f"/rosters/{roster_id}",
        params={"a_page": 2, "a_page_size": 10, "c_page": 2, "c_page_size": 20, "tab": "conflicts", "pod_id": pod.id},
    )
    assert detail_ui.status_code == 200
    assert "Showing 21&ndash;31 of 31 records" in detail_ui.text

    # Manual edit preserves a_page, a_page_size, c_page, c_page_size, tab, and pod_id in redirect
    add_res = client.post(
        f"/rosters/{roster_id}/assignments",
        data={
            "assignment_date": "2029-01-01",
            "brand_process_id": str(bp.id),
            "employee_id": str(e2_unqual.id),
            "filter_pod_id": str(pod.id),
            "a_page": "2",
            "a_page_size": "10",
            "c_page": "2",
            "c_page_size": "20",
            "tab": "assignments",
        },
        follow_redirects=False,
    )
    assert add_res.status_code == 303
    loc = add_res.headers["location"]
    assert f"pod_id={pod.id}" in loc
    assert "a_page=2" in loc
    assert "a_page_size=10" in loc
    assert "c_page=2" in loc
    assert "c_page_size=20" in loc
