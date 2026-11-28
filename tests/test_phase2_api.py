"""API integration tests for Phase 2 master data routers."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_pods_brands_processes_and_brand_processes_crud(client: TestClient) -> None:
    # Create Pod
    pod_res = client.post(
        "/api/pods", json={"name": "API Pod", "code": "API-POD", "description": "Test"}
    )
    assert pod_res.status_code == 201
    pod_id = pod_res.json()["id"]

    # Duplicate Pod -> 409
    dup_pod = client.post("/api/pods", json={"name": "API Pod", "code": "API-POD"})
    assert dup_pod.status_code == 409

    # Create Brand with invalid pod_id -> 404
    bad_brand = client.post(
        "/api/brands",
        json={
            "pod_id": 9999999,
            "name": "Bad Brand",
            "code": "BAD-BRD",
            "resource_mode": "SINGLE_RESOURCE",
        },
    )
    assert bad_brand.status_code == 404

    # Create Brand
    brand_res = client.post(
        "/api/brands",
        json={
            "pod_id": pod_id,
            "name": "API Brand",
            "code": "API-BRD",
            "resource_mode": "MULTI_RESOURCE",
        },
    )
    assert brand_res.status_code == 201
    brand_id = brand_res.json()["id"]

    # Create Process
    proc_res = client.post(
        "/api/processes", json={"name": "API Proc", "code": "API-PRC"}
    )
    assert proc_res.status_code == 201
    proc_id = proc_res.json()["id"]

    # Create Brand-Process
    bp_res = client.post(
        "/api/brand-processes",
        json={
            "brand_id": brand_id,
            "process_id": proc_id,
            "min_staff_required": 2,
            "target_staff": 3,
            "max_staff_allowed": 4,
            "allow_multi_process_same_employee": False,
            "priority": 50,
        },
    )
    assert bp_res.status_code == 201
    bp_id = bp_res.json()["id"]

    # Update Brand-Process with invalid bounds -> 400
    bad_patch = client.patch(f"/api/brand-processes/{bp_id}", json={"target_staff": 1})
    assert bad_patch.status_code == 400

    # Deactivate Pod -> 200 with is_active=False
    del_pod = client.delete(f"/api/pods/{pod_id}")
    assert del_pod.status_code == 200
    assert del_pod.json()["is_active"] is False


def test_calendar_operating_days_and_holiday_precedence_api(
    client: TestClient,
) -> None:
    pod_id = client.post(
        "/api/pods", json={"name": "Cal API Pod", "code": "CAP-POD"}
    ).json()["id"]
    brand_id = client.post(
        "/api/brands",
        json={
            "pod_id": pod_id,
            "name": "Cal API Brand",
            "code": "CAP-BRD",
            "resource_mode": "SINGLE_RESOURCE",
        },
    ).json()["id"]
    proc_id = client.post(
        "/api/processes", json={"name": "Cal API Proc", "code": "CAP-PRC"}
    ).json()["id"]
    bp_id = client.post(
        "/api/brand-processes", json={"brand_id": brand_id, "process_id": proc_id}
    ).json()["id"]

    # Upsert Operating Day (Monday = 0)
    op_res = client.put(
        f"/api/calendar/brand-processes/{bp_id}/operating-days/0",
        json={"is_operating": True, "min_staff_override": 1, "max_staff_override": 2},
    )
    assert op_res.status_code == 200
    assert op_res.json()["day_of_week"] == 0

    # Invalid override bounds -> 422
    bad_op = client.put(
        f"/api/calendar/brand-processes/{bp_id}/operating-days/1",
        json={"is_operating": True, "min_staff_override": 3, "max_staff_override": 1},
    )
    assert bad_op.status_code == 422

    # Create Public Holiday
    h_res = client.post(
        "/api/calendar/holidays",
        json={"holiday_date": "2027-08-15", "name": "API Holiday"},
    )
    assert h_res.status_code == 201
    h_id = h_res.json()["id"]

    # Fallback -> CLOSED
    eff1 = client.get(
        f"/api/calendar/brand-processes/{bp_id}/effective-holiday-policy",
        params={"holiday_date": "2027-08-15"},
    )
    assert eff1.status_code == 200
    assert eff1.json()["policy_type"] == "CLOSED"
    assert eff1.json()["source"] == "SYSTEM_FALLBACK"

    # Brand default -> OPEN_NORMAL
    b_pol = client.put(
        f"/api/calendar/brands/{brand_id}/holiday-policies/{h_id}",
        json={"policy_type": "OPEN_NORMAL"},
    )
    assert b_pol.status_code == 200

    # Process override -> OPEN_REDUCED
    bp_pol = client.put(
        f"/api/calendar/brand-processes/{bp_id}/holiday-policies/{h_id}",
        json={"policy_type": "OPEN_REDUCED", "reduced_min_staff": 1, "reduced_max_staff": 1},
    )
    assert bp_pol.status_code == 200

    eff2 = client.get(
        f"/api/calendar/brand-processes/{bp_id}/effective-holiday-policy",
        params={"holiday_date": "2027-08-15"},
    )
    assert eff2.status_code == 200
    assert eff2.json()["policy_type"] == "OPEN_REDUCED"
    assert eff2.json()["source"] == "PROCESS_OVERRIDE"


def test_employees_skills_weekly_offs_and_leaves_api(client: TestClient) -> None:
    pod_id = client.post(
        "/api/pods", json={"name": "Emp API Pod", "code": "EAP-POD"}
    ).json()["id"]
    brand_id = client.post(
        "/api/brands",
        json={
            "pod_id": pod_id,
            "name": "Emp API Brand",
            "code": "EAP-BRD",
            "resource_mode": "SINGLE_RESOURCE",
        },
    ).json()["id"]
    proc_id = client.post(
        "/api/processes", json={"name": "Emp API Proc", "code": "EAP-PRC"}
    ).json()["id"]
    bp_id = client.post(
        "/api/brand-processes", json={"brand_id": brand_id, "process_id": proc_id}
    ).json()["id"]

    # Create Employee
    emp_res = client.post(
        "/api/employees",
        json={
            "employee_code": "API-EMP-1",
            "full_name": "API User",
            "email": "api.user@smartroster.local",
            "pod_id": pod_id,
            "allow_cross_brand_same_day": True,
        },
    )
    assert emp_res.status_code == 201
    emp_id = emp_res.json()["id"]

    # Assign skill
    sk_res = client.post(
        f"/api/employees/{emp_id}/skills",
        json={"brand_process_id": bp_id, "is_primary": True, "skill_rank": 1},
    )
    assert sk_res.status_code == 201

    # Duplicate skill -> 409
    dup_sk = client.post(
        f"/api/employees/{emp_id}/skills",
        json={"brand_process_id": bp_id},
    )
    assert dup_sk.status_code == 409

    # Add weekly off
    wo_res = client.post(
        f"/api/employees/{emp_id}/weekly-offs",
        json={"day_of_week": 6, "effective_from": "2027-01-01"},
    )
    assert wo_res.status_code == 201

    # Upsert preference
    pref_res = client.put(
        f"/api/employees/{emp_id}/preferences",
        json={"preferred_brand_id": brand_id, "preferred_off_day": 6},
    )
    assert pref_res.status_code == 200

    # Create leave -> Approve -> Reject fails with 409
    lv_res = client.post(
        "/api/leaves",
        json={
            "employee_id": emp_id,
            "leave_type": "PLANNED_LEAVE",
            "start_date": "2027-06-01",
            "end_date": "2027-06-03",
            "reason": "Trip",
        },
    )
    assert lv_res.status_code == 201
    lv_id = lv_res.json()["id"]
    assert lv_res.json()["status"] == "PENDING"

    app_res = client.post(
        f"/api/leaves/{lv_id}/approve", json={"decided_by": "Manager"}
    )
    assert app_res.status_code == 200
    assert app_res.json()["status"] == "APPROVED"

    rej_res = client.post(
        f"/api/leaves/{lv_id}/reject", json={"decided_by": "Manager"}
    )
    assert rej_res.status_code == 409
