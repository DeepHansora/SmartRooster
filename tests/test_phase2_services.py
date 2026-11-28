"""Service-layer tests for Phase 2 master data and business rules."""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.calendar import BrandProcessOperatingDay
from app.models.organization import BrandProcess
from app.schemas.calendar import HolidayPolicyUpsert, OperatingDayUpsert, PublicHolidayCreate
from app.schemas.employee import (
    EmployeeCreate,
    EmployeePreferenceUpsert,
    EmployeeSkillCreate,
    WeeklyOffCreate,
)
from app.schemas.leave import LeaveDecision, LeaveRequestCreate
from app.schemas.organization import (
    BrandCreate,
    BrandProcessCreate,
    BrandProcessUpdate,
    PodCreate,
    ProcessCreate,
)
from app.services.calendar import CalendarService
from app.services.employee import EmployeeService
from app.services.exceptions import BusinessRuleError, ConflictError, NotFoundError
from app.services.leave import LeaveService
from app.services.organization import OrganizationService


def test_organization_service_staffing_bounds_and_duplicates(
    db_session: Session,
) -> None:
    org = OrganizationService(db_session)
    pod = org.create_pod(PodCreate(name="Svc Pod", code="SVC-POD"))
    brand = org.create_brand(
        BrandCreate(
            pod_id=pod.id,
            name="Svc Brand",
            code="SVC-BRD",
            resource_mode="MULTI_RESOURCE",
        )
    )
    proc = org.create_process(ProcessCreate(name="Svc Proc", code="SVC-PROC"))
    bp = org.create_brand_process(
        BrandProcessCreate(
            brand_id=brand.id,
            process_id=proc.id,
            min_staff_required=2,
            target_staff=3,
            max_staff_allowed=4,
        )
    )

    with pytest.raises(ConflictError):
        org.create_brand_process(
            BrandProcessCreate(brand_id=brand.id, process_id=proc.id)
        )

    with pytest.raises(BusinessRuleError):
        org.update_brand_process(bp.id, BrandProcessUpdate(target_staff=5))


def test_holiday_policy_precedence_process_gt_brand_gt_closed(
    db_session: Session,
) -> None:
    org = OrganizationService(db_session)
    cal = CalendarService(db_session)

    pod = org.create_pod(PodCreate(name="Cal Pod", code="CAL-POD"))
    brand = org.create_brand(
        BrandCreate(
            pod_id=pod.id,
            name="Cal Brand",
            code="CAL-BRD",
            resource_mode="SINGLE_RESOURCE",
        )
    )
    proc = org.create_process(ProcessCreate(name="Cal Proc", code="CAL-PROC"))
    bp = org.create_brand_process(
        BrandProcessCreate(brand_id=brand.id, process_id=proc.id)
    )

    h_date = date(2027, 5, 1)
    holiday = cal.create_holiday(
        PublicHolidayCreate(holiday_date=h_date, name="Test Holiday")
    )

    # 1. No policy -> SYSTEM_FALLBACK (CLOSED)
    res_fallback = cal.resolve_holiday_policy(bp.id, h_date)
    assert res_fallback.is_public_holiday is True
    assert res_fallback.policy_type == "CLOSED"
    assert res_fallback.source == "SYSTEM_FALLBACK"

    # 2. Brand default -> BRAND_DEFAULT (OPEN_NORMAL)
    cal.upsert_brand_holiday_policy(
        brand.id, holiday.id, HolidayPolicyUpsert(policy_type="OPEN_NORMAL")
    )
    res_brand = cal.resolve_holiday_policy(bp.id, h_date)
    assert res_brand.policy_type == "OPEN_NORMAL"
    assert res_brand.source == "BRAND_DEFAULT"

    # 3. Process override -> PROCESS_OVERRIDE (OPEN_REDUCED)
    cal.upsert_bp_holiday_policy(
        bp.id,
        holiday.id,
        HolidayPolicyUpsert(
            policy_type="OPEN_REDUCED", reduced_min_staff=1, reduced_max_staff=1
        ),
    )
    res_proc = cal.resolve_holiday_policy(bp.id, h_date)
    assert res_proc.policy_type == "OPEN_REDUCED"
    assert res_proc.source == "PROCESS_OVERRIDE"
    assert res_proc.reduced_min_staff == 1

    # 4. Non-holiday date -> NOT_A_HOLIDAY
    res_normal = cal.resolve_holiday_policy(bp.id, date(2027, 5, 2))
    assert res_normal.is_public_holiday is False
    assert res_normal.source == "NOT_A_HOLIDAY"


def test_employee_skills_weekly_offs_and_preferences(db_session: Session) -> None:
    org = OrganizationService(db_session)
    emp_svc = EmployeeService(db_session)

    pod = org.create_pod(PodCreate(name="Emp Pod", code="EMP-POD"))
    b1 = org.create_brand(
        BrandCreate(
            pod_id=pod.id,
            name="Brand One",
            code="BRD-1",
            resource_mode="SINGLE_RESOURCE",
        )
    )
    b2 = org.create_brand(
        BrandCreate(
            pod_id=pod.id,
            name="Brand Two",
            code="BRD-2",
            resource_mode="MULTI_RESOURCE",
        )
    )
    p1 = org.create_process(ProcessCreate(name="Proc One", code="PRC-1"))
    bp1 = org.create_brand_process(BrandProcessCreate(brand_id=b1.id, process_id=p1.id))
    bp2 = org.create_brand_process(BrandProcessCreate(brand_id=b2.id, process_id=p1.id))

    emp = emp_svc.create_employee(
        EmployeeCreate(
            employee_code="T-EMP-001",
            full_name="Test Employee",
            email="t.emp001@smartroster.local",
            pod_id=pod.id,
        )
    )
    assert emp.allow_cross_brand_same_day is False

    # Map to multiple brands/processes
    emp_svc.assign_skill(
        emp.id, EmployeeSkillCreate(brand_process_id=bp1.id, is_primary=True, skill_rank=1)
    )
    emp_svc.assign_skill(
        emp.id, EmployeeSkillCreate(brand_process_id=bp2.id, is_primary=False, skill_rank=2)
    )
    assert len(emp_svc.list_skills(emp.id)) == 2

    # Effective-dated weekly offs (H1: Sat/Sun, H2: Mon/Sun)
    emp_svc.add_weekly_off(
        emp.id,
        WeeklyOffCreate(
            day_of_week=5, effective_from=date(2027, 1, 1), effective_to=date(2027, 6, 30)
        ),
    )
    emp_svc.add_weekly_off(
        emp.id,
        WeeklyOffCreate(
            day_of_week=6, effective_from=date(2027, 1, 1), effective_to=date(2027, 6, 30)
        ),
    )
    emp_svc.add_weekly_off(
        emp.id, WeeklyOffCreate(day_of_week=0, effective_from=date(2027, 7, 1))
    )
    emp_svc.add_weekly_off(
        emp.id, WeeklyOffCreate(day_of_week=6, effective_from=date(2027, 7, 1))
    )

    h1_offs = emp_svc.list_weekly_offs(emp.id, on_date=date(2027, 3, 15))
    assert {w.day_of_week for w in h1_offs} == {5, 6}

    h2_offs = emp_svc.list_weekly_offs(emp.id, on_date=date(2027, 8, 15))
    assert {w.day_of_week for w in h2_offs} == {0, 6}

    # Preferences
    pref = emp_svc.upsert_preference(
        emp.id,
        EmployeePreferenceUpsert(
            preferred_brand_id=b1.id, preferred_off_day=6, max_work_days_per_week_pref=5
        ),
    )
    assert pref.preferred_brand_id == b1.id


def test_leave_status_transitions(db_session: Session) -> None:
    emp_svc = EmployeeService(db_session)
    leave_svc = LeaveService(db_session)

    emp = emp_svc.create_employee(
        EmployeeCreate(
            employee_code="T-EMP-002",
            full_name="Leave Tester",
            email="t.emp002@smartroster.local",
        )
    )
    leave = leave_svc.create_leave(
        LeaveRequestCreate(
            employee_id=emp.id,
            leave_type="PLANNED_LEAVE",
            start_date=date(2027, 4, 10),
            end_date=date(2027, 4, 12),
            reason="Vacation",
        )
    )
    assert leave.status == "PENDING"

    approved = leave_svc.approve_leave(leave.id, LeaveDecision(decided_by="Mgr"))
    assert approved.status == "APPROVED"

    # Cannot reject an already APPROVED leave
    with pytest.raises(ConflictError):
        leave_svc.reject_leave(leave.id, LeaveDecision(decided_by="Mgr"))

    # Can cancel an APPROVED leave
    cancelled = leave_svc.cancel_leave(leave.id, LeaveDecision(decided_by="Mgr"))
    assert cancelled.status == "CANCELLED"

    # Cannot approve a CANCELLED leave
    with pytest.raises(ConflictError):
        leave_svc.approve_leave(leave.id, LeaveDecision(decided_by="Mgr"))

    # Missing leave raises NotFoundError
    with pytest.raises(NotFoundError):
        leave_svc.get_leave(99999999)


def test_create_brand_process_initializes_seven_operating_days_and_edit_preserves_them(
    db_session: Session,
) -> None:
    org = OrganizationService(db_session)
    cal = CalendarService(db_session)

    pod = org.create_pod(PodCreate(name="OpDay Pod", code="OPD-POD"))
    brand = org.create_brand(
        BrandCreate(
            pod_id=pod.id,
            name="OpDay Brand",
            code="OPD-BRD",
            resource_mode="SINGLE_RESOURCE",
        )
    )
    proc = org.create_process(ProcessCreate(name="OpDay Proc", code="OPD-PRC"))
    bp = org.create_brand_process(
        BrandProcessCreate(brand_id=brand.id, process_id=proc.id)
    )

    op_days = cal.list_operating_days(bp.id)
    assert len(op_days) == 7
    assert [od.day_of_week for od in op_days] == list(range(7))
    assert all(od.is_operating is True for od in op_days)
    assert all(od.min_staff_override is None and od.max_staff_override is None for od in op_days)

    # Customize Sunday (day 6) to closed, then edit BrandProcess -> Sunday must stay closed
    cal.upsert_operating_day(bp.id, 6, OperatingDayUpsert(is_operating=False))
    org.update_brand_process(bp.id, BrandProcessUpdate(priority=25))
    updated_days = {od.day_of_week: od for od in cal.list_operating_days(bp.id)}
    assert len(updated_days) == 7
    assert updated_days[6].is_operating is False

    # Duplicate operating day for same (brand_process_id, day_of_week) is rejected by DB
    db_session.add(
        BrandProcessOperatingDay(brand_process_id=bp.id, day_of_week=0, is_operating=True)
    )
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_create_brand_process_rolls_back_atomically_on_failure(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = OrganizationService(db_session)
    pod = org.create_pod(PodCreate(name="Rb Pod", code="RB-POD"))
    brand = org.create_brand(
        BrandCreate(
            pod_id=pod.id,
            name="Rb Brand",
            code="RB-BRD",
            resource_mode="SINGLE_RESOURCE",
        )
    )
    proc = org.create_process(ProcessCreate(name="Rb Proc", code="RB-PRC"))

    def _fail_commit() -> None:
        raise RuntimeError("Simulated commit failure")

    monkeypatch.setattr(db_session, "commit", _fail_commit)
    with pytest.raises(RuntimeError, match="Simulated commit failure"):
        org.create_brand_process(
            BrandProcessCreate(brand_id=brand.id, process_id=proc.id)
        )

    assert (
        db_session.scalar(
            select(BrandProcess).where(
                BrandProcess.brand_id == brand.id, BrandProcess.process_id == proc.id
            )
        )
        is None
    )

