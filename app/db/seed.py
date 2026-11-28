"""Idempotent seed script for SmartRoster master data.

Safe to run multiple times: checks natural unique keys before inserting
and never deletes or truncates existing data.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models import (
    Brand,
    BrandHolidayPolicy,
    BrandProcess,
    BrandProcessHolidayPolicy,
    BrandProcessOperatingDay,
    Employee,
    EmployeeBrandProcess,
    EmployeePreference,
    EmployeeWeeklyOff,
    LeaveRequest,
    Pod,
    Process,
    PublicHoliday,
)


def _seed_pods(db: Session) -> dict[str, Pod]:
    pod_specs = [
        ("POD-ALPHA", "Pod Alpha", "North America & Global Support"),
        ("POD-BETA", "Pod Beta", "APAC & E-Commerce Operations"),
        ("POD-GAMMA", "Pod Gamma", "Enterprise & Escalations"),
    ]
    pods: dict[str, Pod] = {}
    for code, name, description in pod_specs:
        pod = db.scalar(select(Pod).where(Pod.code == code))
        if pod is None:
            pod = Pod(code=code, name=name, description=description, is_active=True)
            db.add(pod)
            db.flush()
        pods[code] = pod
    return pods


def _seed_brands(db: Session, pods: dict[str, Pod]) -> dict[str, Brand]:
    # 8 SINGLE_RESOURCE (80%) + 2 MULTI_RESOURCE (20%) = 10 brands
    brand_specs = [
        ("BRD-APEX", "Apex Retail", "POD-ALPHA", "SINGLE_RESOURCE"),
        ("BRD-NOVA", "Nova Wellness", "POD-ALPHA", "SINGLE_RESOURCE"),
        ("BRD-PULSE", "Pulse Fitness", "POD-ALPHA", "SINGLE_RESOURCE"),
        ("BRD-ORBIT", "Orbit Tech", "POD-ALPHA", "MULTI_RESOURCE"),
        ("BRD-LUMINA", "Lumina Beauty", "POD-BETA", "SINGLE_RESOURCE"),
        ("BRD-VERVE", "Verve Apparel", "POD-BETA", "SINGLE_RESOURCE"),
        ("BRD-CREST", "Crest Home", "POD-BETA", "SINGLE_RESOURCE"),
        ("BRD-ZENITH", "Zenith Commerce", "POD-BETA", "MULTI_RESOURCE"),
        ("BRD-AURA", "Aura Luxury", "POD-GAMMA", "SINGLE_RESOURCE"),
        ("BRD-STRIDE", "Stride Logistics", "POD-GAMMA", "SINGLE_RESOURCE"),
    ]
    brands: dict[str, Brand] = {}
    for code, name, pod_code, resource_mode in brand_specs:
        brand = db.scalar(select(Brand).where(Brand.code == code))
        if brand is None:
            brand = Brand(
                code=code,
                name=name,
                pod_id=pods[pod_code].id,
                resource_mode=resource_mode,
                is_active=True,
            )
            db.add(brand)
            db.flush()
        brands[code] = brand
    return brands


def _seed_processes(db: Session) -> dict[str, Process]:
    process_specs = [
        ("PROC-INB", "Inbound Support", "Customer inbound voice & email support"),
        ("PROC-OUT", "Outbound Follow-up", "Proactive customer follow-up calls"),
        ("PROC-QA", "Quality Audit", "Ticket & call quality assurance"),
        ("PROC-ESC", "Escalations", "Tier-2 escalation handling"),
        ("PROC-CHAT", "Live Chat Support", "Real-time chat support"),
    ]
    processes: dict[str, Process] = {}
    for code, name, description in process_specs:
        proc = db.scalar(select(Process).where(Process.code == code))
        if proc is None:
            proc = Process(
                code=code, name=name, description=description, is_active=True
            )
            db.add(proc)
            db.flush()
        processes[code] = proc
    return processes


def _seed_brand_processes(
    db: Session,
    brands: dict[str, Brand],
    processes: dict[str, Process],
) -> dict[tuple[str, str], BrandProcess]:
    # (brand_code, proc_code, min, target, max, allow_multi_proc, priority)
    bp_specs = [
        ("BRD-APEX", "PROC-INB", 1, 1, 1, True, 100),
        ("BRD-APEX", "PROC-QA", 1, 1, 1, True, 120),
        ("BRD-NOVA", "PROC-INB", 1, 1, 1, True, 100),
        ("BRD-PULSE", "PROC-CHAT", 1, 1, 1, True, 100),
        ("BRD-PULSE", "PROC-OUT", 1, 1, 1, True, 130),
        ("BRD-ORBIT", "PROC-INB", 2, 3, 3, False, 50),
        ("BRD-ORBIT", "PROC-ESC", 1, 1, 2, False, 40),
        ("BRD-LUMINA", "PROC-INB", 1, 1, 1, False, 100),
        ("BRD-VERVE", "PROC-CHAT", 1, 1, 1, False, 100),
        ("BRD-CREST", "PROC-INB", 1, 1, 1, False, 100),
        ("BRD-ZENITH", "PROC-INB", 2, 2, 3, False, 50),
        ("BRD-ZENITH", "PROC-QA", 1, 1, 2, False, 60),
        ("BRD-AURA", "PROC-ESC", 1, 1, 1, False, 80),
        ("BRD-STRIDE", "PROC-OUT", 1, 1, 1, False, 100),
    ]
    brand_processes: dict[tuple[str, str], BrandProcess] = {}
    for b_code, p_code, min_s, target_s, max_s, multi_p, prio in bp_specs:
        brand_id = brands[b_code].id
        proc_id = processes[p_code].id
        bp = db.scalar(
            select(BrandProcess).where(
                BrandProcess.brand_id == brand_id,
                BrandProcess.process_id == proc_id,
            )
        )
        if bp is None:
            bp = BrandProcess(
                brand_id=brand_id,
                process_id=proc_id,
                min_staff_required=min_s,
                target_staff=target_s,
                max_staff_allowed=max_s,
                allow_multi_process_same_employee=multi_p,
                priority=prio,
                is_active=True,
            )
            db.add(bp)
            db.flush()
        brand_processes[(b_code, p_code)] = bp
    return brand_processes


def _seed_operating_days(
    db: Session, brand_processes: dict[tuple[str, str], BrandProcess]
) -> int:
    # Schedules:
    # - 24x7 (all 7 days) for ORBIT/ZENITH Inbound
    # - Mon-Sat (0..5) for APEX, PULSE, AURA
    # - Mon-Fri (0..4) for remaining brand-processes
    seven_day = {("BRD-ORBIT", "PROC-INB"), ("BRD-ZENITH", "PROC-INB")}
    mon_sat = {
        ("BRD-APEX", "PROC-INB"),
        ("BRD-APEX", "PROC-QA"),
        ("BRD-PULSE", "PROC-CHAT"),
        ("BRD-AURA", "PROC-ESC"),
        ("BRD-ORBIT", "PROC-ESC"),
    }
    count = 0
    for key, bp in brand_processes.items():
        for dow in range(7):
            if key in seven_day:
                is_op = True
            elif key in mon_sat:
                is_op = dow <= 5
            else:
                is_op = dow <= 4

            min_ovr = 1 if (key == ("BRD-ORBIT", "PROC-INB") and dow >= 5) else None
            max_ovr = 2 if (key == ("BRD-ORBIT", "PROC-INB") and dow >= 5) else None

            existing = db.scalar(
                select(BrandProcessOperatingDay).where(
                    BrandProcessOperatingDay.brand_process_id == bp.id,
                    BrandProcessOperatingDay.day_of_week == dow,
                )
            )
            if existing is None:
                db.add(
                    BrandProcessOperatingDay(
                        brand_process_id=bp.id,
                        day_of_week=dow,
                        is_operating=is_op,
                        min_staff_override=min_ovr,
                        max_staff_override=max_ovr,
                    )
                )
            count += 1
    db.flush()
    return count


def _seed_holidays_and_policies(
    db: Session,
    brands: dict[str, Brand],
    brand_processes: dict[tuple[str, str], BrandProcess],
) -> tuple[int, int, int]:
    holiday_specs = [
        (date(2026, 1, 1), "New Year's Day", "Global New Year holiday"),
        (date(2026, 1, 26), "Republic Day", "National public holiday"),
        (date(2026, 12, 25), "Christmas Day", "Year-end public holiday"),
    ]
    holidays: dict[date, PublicHoliday] = {}
    for h_date, name, desc in holiday_specs:
        h = db.scalar(
            select(PublicHoliday).where(
                PublicHoliday.holiday_date == h_date,
                PublicHoliday.name == name,
            )
        )
        if h is None:
            h = PublicHoliday(holiday_date=h_date, name=name, description=desc)
            db.add(h)
            db.flush()
        holidays[h_date] = h

    # Brand-level defaults (intentionally leave BRD-STRIDE/BRD-CREST unconfigured on some dates to test CLOSED fallback)
    brand_policy_specs = [
        ("BRD-APEX", date(2026, 1, 1), "CLOSED", None, None),
        ("BRD-APEX", date(2026, 1, 26), "OPEN_NORMAL", None, None),
        ("BRD-ORBIT", date(2026, 1, 1), "OPEN_REDUCED", 1, 2),
        ("BRD-ORBIT", date(2026, 1, 26), "CLOSED", None, None),
        ("BRD-ORBIT", date(2026, 12, 25), "OPEN_REDUCED", 1, 2),
        ("BRD-ZENITH", date(2026, 1, 1), "OPEN_NORMAL", None, None),
        ("BRD-ZENITH", date(2026, 1, 26), "OPEN_REDUCED", 1, 2),
        ("BRD-AURA", date(2026, 12, 25), "CLOSED", None, None),
    ]
    bp_count = 0
    for b_code, h_date, p_type, r_min, r_max in brand_policy_specs:
        existing = db.scalar(
            select(BrandHolidayPolicy).where(
                BrandHolidayPolicy.brand_id == brands[b_code].id,
                BrandHolidayPolicy.public_holiday_id == holidays[h_date].id,
            )
        )
        if existing is None:
            db.add(
                BrandHolidayPolicy(
                    brand_id=brands[b_code].id,
                    public_holiday_id=holidays[h_date].id,
                    policy_type=p_type,
                    reduced_min_staff=r_min,
                    reduced_max_staff=r_max,
                )
            )
        bp_count += 1

    # Brand-process overrides (precedence over brand default)
    bp_override_specs = [
        ("BRD-ORBIT", "PROC-ESC", date(2026, 1, 26), "OPEN_REDUCED", 1, 1),
        ("BRD-ZENITH", "PROC-QA", date(2026, 1, 1), "CLOSED", None, None),
    ]
    bpo_count = 0
    for b_code, p_code, h_date, p_type, r_min, r_max in bp_override_specs:
        bp_id = brand_processes[(b_code, p_code)].id
        h_id = holidays[h_date].id
        existing = db.scalar(
            select(BrandProcessHolidayPolicy).where(
                BrandProcessHolidayPolicy.brand_process_id == bp_id,
                BrandProcessHolidayPolicy.public_holiday_id == h_id,
            )
        )
        if existing is None:
            db.add(
                BrandProcessHolidayPolicy(
                    brand_process_id=bp_id,
                    public_holiday_id=h_id,
                    policy_type=p_type,
                    reduced_min_staff=r_min,
                    reduced_max_staff=r_max,
                )
            )
        bpo_count += 1

    db.flush()
    return len(holidays), bp_count, bpo_count


def _seed_employees(db: Session, pods: dict[str, Pod]) -> list[Employee]:
    # 32 employees across 3 pods
    names = [
        "Aarav Sharma", "Diya Patel", "Rohan Verma", "Ananya Nair",
        "Kabir Mehta", "Sneha Iyer", "Vikram Joshi", "Pooja Kulkarni",
        "Arjun Reddy", "Meera Krishnan", "Siddharth Rao", "Neha Gupta",
        "Karan Malhotra", "Riya Banerjee", "Aditya Menon", "Tanvi Deshmukh",
        "Nikhil Chatterjee", "Ishita Bose", "Pranav Kapoor", "Shreya Saxena",
        "Rahul Tiwari", "Kavya Sundaram", "Manish Agarwal", "Nandini Das",
        "Varun Bhatia", "Swati Mishra", "Deepak Choudhary", "Aditi Kulkarni",
        "Gaurav Sinha", "Pallavi Hegde", "Harsh Vardhan", "Kritika Jain",
    ]
    pod_cycle = ["POD-ALPHA", "POD-BETA", "POD-GAMMA"]
    cross_brand_indices = {4, 11, 18, 24, 30}  # 5 employees permitted cross-brand

    employees: list[Employee] = []
    for idx, full_name in enumerate(names, start=1):
        emp_code = f"EMP-{idx:03d}"
        email = f"{full_name.lower().replace(' ', '.')}@smartroster.local"
        pod_code = pod_cycle[(idx - 1) % len(pod_cycle)]
        designation = (
            "Senior Specialist" if (idx - 1) in cross_brand_indices
            else ("QA Analyst" if idx % 5 == 0 else "Operations Associate")
        )
        emp = db.scalar(select(Employee).where(Employee.employee_code == emp_code))
        if emp is None:
            emp = Employee(
                employee_code=emp_code,
                full_name=full_name,
                email=email,
                pod_id=pods[pod_code].id,
                designation=designation,
                allow_cross_brand_same_day=((idx - 1) in cross_brand_indices),
                max_consecutive_work_days=5 if idx % 7 == 0 else 6,
                is_active=True,
                joined_on=date(2025, 1, 15),
            )
            db.add(emp)
            db.flush()
        employees.append(emp)
    return employees


def _seed_employee_skills(
    db: Session,
    employees: list[Employee],
    brand_processes: dict[tuple[str, str], BrandProcess],
) -> int:
    bp_keys = list(brand_processes.keys())
    count = 0
    for idx, emp in enumerate(employees):
        primary_key = bp_keys[idx % len(bp_keys)]
        secondary_key = bp_keys[(idx + 3) % len(bp_keys)]
        # Also give APEX / PULSE employees multi-process skill within same brand
        extra_keys: list[tuple[str, str]] = []
        if primary_key[0] == "BRD-APEX":
            extra_keys.append(("BRD-APEX", "PROC-QA"))
        elif primary_key[0] == "BRD-PULSE":
            extra_keys.append(("BRD-PULSE", "PROC-OUT"))

        assigned_keys: list[tuple[tuple[str, str], bool, int]] = [(primary_key, True, 1)]
        seen = {primary_key}
        for rank, key in enumerate([secondary_key, *extra_keys], start=2):
            if key not in seen:
                assigned_keys.append((key, False, rank))
                seen.add(key)

        for key, is_primary, rank in assigned_keys:
            bp_id = brand_processes[key].id
            existing = db.scalar(
                select(EmployeeBrandProcess).where(
                    EmployeeBrandProcess.employee_id == emp.id,
                    EmployeeBrandProcess.brand_process_id == bp_id,
                )
            )
            if existing is None:
                db.add(
                    EmployeeBrandProcess(
                        employee_id=emp.id,
                        brand_process_id=bp_id,
                        is_primary=is_primary,
                        skill_rank=rank,
                        is_active=True,
                    )
                )
            count += 1
    db.flush()
    return count


def _seed_weekly_offs(db: Session, employees: list[Employee]) -> int:
    patterns = [
        [5, 6],  # Sat, Sun
        [6, 0],  # Sun, Mon
        [1, 2],  # Tue, Wed
        [3, 4],  # Thu, Fri
        [6],     # Sun only
    ]
    count = 0
    for idx, emp in enumerate(employees):
        if idx in (0, 1):
            # Effective-dated weekly off transition for first 2 employees
            rows = [
                (5, date(2026, 1, 1), date(2026, 6, 30)),
                (6, date(2026, 1, 1), date(2026, 6, 30)),
                (0, date(2026, 7, 1), None),
                (6, date(2026, 7, 1), None),
            ]
        else:
            days = patterns[idx % len(patterns)]
            rows = [(d, date(2020, 1, 1), None) for d in days]

        for dow, eff_from, eff_to in rows:
            existing = db.scalar(
                select(EmployeeWeeklyOff).where(
                    EmployeeWeeklyOff.employee_id == emp.id,
                    EmployeeWeeklyOff.day_of_week == dow,
                    EmployeeWeeklyOff.effective_from == eff_from,
                )
            )
            if existing is None:
                db.add(
                    EmployeeWeeklyOff(
                        employee_id=emp.id,
                        day_of_week=dow,
                        effective_from=eff_from,
                        effective_to=eff_to,
                    )
                )
            count += 1
    db.flush()
    return count


def _seed_preferences(
    db: Session, employees: list[Employee], brands: dict[str, Brand]
) -> int:
    brand_list = list(brands.values())
    count = 0
    for idx, emp in enumerate(employees):
        existing = db.scalar(
            select(EmployeePreference).where(EmployeePreference.employee_id == emp.id)
        )
        if existing is None:
            db.add(
                EmployeePreference(
                    employee_id=emp.id,
                    preferred_brand_id=brand_list[idx % len(brand_list)].id,
                    preferred_off_day=6 if idx % 2 == 0 else 5,
                    max_work_days_per_week_pref=5,
                    notes="Seeded default preference",
                )
            )
        count += 1
    db.flush()
    return count


def _seed_leave_requests(db: Session, employees: list[Employee]) -> int:
    now_utc = datetime.now(timezone.utc)
    leave_specs = [
        (0, "PLANNED_LEAVE", date(2026, 11, 10), date(2026, 11, 12), "APPROVED", "Family trip", "Manager One"),
        (3, "COMP_OFF", date(2026, 11, 16), date(2026, 11, 16), "APPROVED", "Holiday coverage comp-off", "Manager One"),
        (7, "SICK_LEAVE", date(2026, 11, 18), date(2026, 11, 19), "APPROVED", "Medical rest", "Manager One"),
        (12, "PLANNED_LEAVE", date(2026, 11, 24), date(2026, 11, 25), "PENDING", "Personal errand", None),
        (18, "PLANNED_LEAVE", date(2026, 11, 20), date(2026, 11, 21), "REJECTED", "Peak coverage period", "Manager One"),
    ]
    count = 0
    for emp_idx, l_type, s_date, e_date, status, reason, approver in leave_specs:
        emp = employees[emp_idx]
        existing = db.scalar(
            select(LeaveRequest).where(
                LeaveRequest.employee_id == emp.id,
                LeaveRequest.leave_type == l_type,
                LeaveRequest.start_date == s_date,
                LeaveRequest.end_date == e_date,
            )
        )
        if existing is None:
            db.add(
                LeaveRequest(
                    employee_id=emp.id,
                    leave_type=l_type,
                    start_date=s_date,
                    end_date=e_date,
                    status=status,
                    reason=reason,
                    approved_by=approver,
                    approved_at=now_utc if approver else None,
                )
            )
        count += 1
    db.flush()
    return count


def seed_all(db: Session) -> dict[str, int]:
    """Populate all master tables idempotently and return record counts."""
    pods = _seed_pods(db)
    brands = _seed_brands(db, pods)
    processes = _seed_processes(db)
    brand_processes = _seed_brand_processes(db, brands, processes)
    op_days_count = _seed_operating_days(db, brand_processes)
    holiday_count, brand_holiday_count, bp_holiday_count = _seed_holidays_and_policies(
        db, brands, brand_processes
    )
    employees = _seed_employees(db, pods)
    skill_count = _seed_employee_skills(db, employees, brand_processes)
    weekly_off_count = _seed_weekly_offs(db, employees)
    pref_count = _seed_preferences(db, employees, brands)
    leave_count = _seed_leave_requests(db, employees)

    return {
        "pods": len(pods),
        "brands": len(brands),
        "processes": len(processes),
        "brand_processes": len(brand_processes),
        "brand_process_operating_days": op_days_count,
        "public_holidays": holiday_count,
        "brand_holiday_policies": brand_holiday_count,
        "brand_process_holiday_policies": bp_holiday_count,
        "employees": len(employees),
        "employee_brand_processes": skill_count,
        "employee_weekly_offs": weekly_off_count,
        "employee_preferences": pref_count,
        "leave_requests": leave_count,
    }


def main() -> None:
    """CLI entrypoint for running the seed script against the configured database."""
    with SessionLocal() as db:
        counts = seed_all(db)
        db.commit()
    print("SmartRoster seed completed:")
    for entity, count in counts.items():
        print(f"  - {entity}: {count}")


if __name__ == "__main__":
    main()
