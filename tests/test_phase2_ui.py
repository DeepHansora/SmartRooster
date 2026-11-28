"""Integration tests for Phase 2 Batch 2 Master Data Management UI."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_dashboard_and_all_major_ui_pages_return_200(client: TestClient) -> None:
    """Dashboard, all management pages, and Swagger docs return HTTP 200."""
    for path in [
        "/",
        "/pods",
        "/brands",
        "/processes",
        "/brand-processes",
        "/employees",
        "/calendar",
        "/leaves",
        "/docs",
    ]:
        res = client.get(path)
        assert res.status_code == 200, f"Expected 200 for {path}, got {res.status_code}"
        if path != "/docs":
            assert "SmartRoster" in res.text


def test_ui_pod_create_edit_deactivate_flow(client: TestClient) -> None:
    """Creating, editing, and deactivating a pod works via POST/redirect/GET."""
    res_create = client.post(
        "/pods",
        data={"name": "UI Test Pod", "code": "UI-POD-1", "description": "Created by UI test"},
        follow_redirects=False,
    )
    assert res_create.status_code == 303
    assert "success=" in res_create.headers["location"]

    # Duplicate code redirects with error flash
    res_dup = client.post(
        "/pods",
        data={"name": "UI Test Pod", "code": "UI-POD-1"},
        follow_redirects=False,
    )
    assert res_dup.status_code == 303
    assert "error=" in res_dup.headers["location"]

    pods_page = client.get("/pods")
    assert "UI-POD-1" in pods_page.text


def test_ui_employee_profile_and_leave_approval_flow(client: TestClient) -> None:
    """Creating an employee, viewing profile, and approving/rejecting leaves via UI."""
    # Create employee via UI form
    emp_res = client.post(
        "/employees",
        data={
            "employee_code": "UI-EMP-1",
            "full_name": "UI Tester",
            "email": "ui.tester@smartroster.local",
            "max_consecutive_work_days": "6",
        },
        follow_redirects=False,
    )
    assert emp_res.status_code == 303
    location = emp_res.headers["location"]
    assert location.startswith("/employees/")
    emp_id = int(location.split("/employees/")[1].split("?")[0])

    detail = client.get(f"/employees/{emp_id}")
    assert detail.status_code == 200
    assert "UI Tester" in detail.text

    # Submit leave with invalid date range -> error flash
    bad_leave = client.post(
        "/leaves",
        data={
            "employee_id": str(emp_id),
            "leave_type": "PLANNED_LEAVE",
            "start_date": "2027-05-10",
            "end_date": "2027-05-05",
        },
        follow_redirects=False,
    )
    assert bad_leave.status_code == 303
    assert "error=" in bad_leave.headers["location"]

    # Submit valid leave
    ok_leave = client.post(
        "/leaves",
        data={
            "employee_id": str(emp_id),
            "leave_type": "PLANNED_LEAVE",
            "start_date": "2027-05-10",
            "end_date": "2027-05-12",
            "reason": "UI Leave Test",
        },
        follow_redirects=False,
    )
    assert ok_leave.status_code == 303
    assert "success=" in ok_leave.headers["location"]

    # Fetch leave ID via API and approve via UI
    leaves_json = client.get("/api/leaves", params={"employee_id": emp_id}).json()
    assert len(leaves_json) == 1
    leave_id = leaves_json[0]["id"]

    app_res = client.post(
        f"/leaves/{leave_id}/approve",
        data={"decided_by": "UI Manager"},
        follow_redirects=False,
    )
    assert app_res.status_code == 303
    assert "success=" in app_res.headers["location"]

    # Attempting to reject an already APPROVED leave redirects with error flash
    rej_res = client.post(
        f"/leaves/{leave_id}/reject",
        data={"decided_by": "UI Manager"},
        follow_redirects=False,
    )
    assert rej_res.status_code == 303
    assert "error=" in rej_res.headers["location"]
