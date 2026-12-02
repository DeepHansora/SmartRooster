"""FastAPI HTML UI routes for SmartRoster Master Data Management."""

from __future__ import annotations

from datetime import date
import calendar
from pathlib import Path
from urllib.parse import quote_plus, urlencode

from fastapi import APIRouter, Depends, Form, Query, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.calendar import (
    HolidayPolicyUpsert,
    OperatingDayUpsert,
    PublicHolidayCreate,
)
from app.schemas.employee import (
    EmployeeCreate,
    EmployeePreferenceUpsert,
    EmployeeSkillCreate,
    EmployeeSkillUpdate,
    EmployeeUpdate,
    WeeklyOffCreate,
)
from app.schemas.leave import LeaveDecision, LeaveRequestCreate
from app.schemas.pagination import (
    DEFAULT_MASTER_PAGE_SIZE,
    DEFAULT_ROSTER_DETAIL_PAGE_SIZE,
    DEFAULT_ROSTER_LIST_PAGE_SIZE,
    clamp_ui_page,
    compute_total_pages,
    normalize_ui_page_size,
)
from app.schemas.roster import (
    RosterAssignmentCreate,
    RosterAssignmentReplace,
    RosterGenerateRequest,
    RosterPublishRequest,
)
from app.schemas.organization import (
    BrandCreate,
    BrandProcessCreate,
    BrandProcessUpdate,
    BrandUpdate,
    PodCreate,
    PodUpdate,
    ProcessCreate,
    ProcessUpdate,
)
from app.services.calendar import CalendarService
from app.services.employee import EmployeeService
from app.services.exceptions import DomainError
from app.services.leave import LeaveService
from app.services.organization import OrganizationService
from app.services.roster import RosterService

TEMPLATES_DIR = Path(__file__).resolve().parent.parent.parent / "templates"
router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

WEEKDAYS: list[tuple[int, str]] = [
    (0, "Monday"),
    (1, "Tuesday"),
    (2, "Wednesday"),
    (3, "Thursday"),
    (4, "Friday"),
    (5, "Saturday"),
    (6, "Sunday"),
]
WEEKDAY_MAP: dict[int, str] = dict(WEEKDAYS)


def _redirect(path: str, *, success: str | None = None, error: str | None = None) -> RedirectResponse:
    sep = "&" if "?" in path else "?"
    if success:
        path = f"{path}{sep}success={quote_plus(success)}"
    elif error:
        path = f"{path}{sep}error={quote_plus(error)}"
    return RedirectResponse(url=path, status_code=status.HTTP_303_SEE_OTHER)


def _opt_int(val: str | None) -> int | None:
    if val is None or val.strip() == "":
        return None
    return int(val)


def _opt_date(val: str | None) -> date | None:
    if val is None or val.strip() == "":
        return None
    return date.fromisoformat(val)


def _opt_str(val: str | None) -> str | None:
    if val is None or val.strip() == "":
        return None
    return val.strip()


def _friendly_error(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        return "; ".join(err["msg"] for err in exc.errors())
    return str(exc)


def _build_pagination_ctx(
    *,
    base_url: str,
    page: int,
    page_size: int,
    total_count: int,
    extra_params: dict[str, str] | None = None,
    page_param: str = "page",
    size_param: str = "page_size",
) -> dict:
    total_pages = compute_total_pages(total_count, page_size)
    eff_page = clamp_ui_page(page, total_pages)
    clean_extra = {k: v for k, v in (extra_params or {}).items() if v != ""}

    def _url_for(p: int) -> str:
        params = {**clean_extra, page_param: str(p), size_param: str(page_size)}
        return f"{base_url}?{urlencode(params)}"

    start_idx = (eff_page - 1) * page_size + 1 if total_count > 0 else 0
    end_idx = min(eff_page * page_size, total_count)

    window_start = max(1, eff_page - 2)
    window_end = min(total_pages, eff_page + 2)
    page_links = [{"num": p, "url": _url_for(p)} for p in range(window_start, window_end + 1)]

    return {
        "base_url": base_url,
        "page": eff_page,
        "page_size": page_size,
        "total_count": total_count,
        "total_pages": total_pages,
        "start_idx": start_idx,
        "end_idx": end_idx,
        "extra_params": clean_extra,
        "page_param": page_param,
        "size_param": size_param,
        "prev_url": _url_for(eff_page - 1) if eff_page > 1 else None,
        "next_url": _url_for(eff_page + 1) if eff_page < total_pages else None,
        "page_links": page_links,
    }


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------
@router.get("/", response_class=HTMLResponse)
def dashboard(
    request: Request,
    success: str | None = Query(default=None),
    error: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    org = OrganizationService(db)
    emp_svc = EmployeeService(db)
    leave_svc = LeaveService(db)
    cal_svc = CalendarService(db)

    employees = emp_svc.list_employees()
    brands = org.list_brands()
    pods = org.list_pods()
    processes = org.list_processes()
    brand_processes = org.list_brand_processes()
    holidays = cal_svc.list_holidays()
    leaves = leave_svc.list_leaves()

    stats = {
        "total_employees": len(employees),
        "active_employees": sum(1 for e in employees if e.is_active),
        "total_brands": len(brands),
        "single_resource_brands": sum(1 for b in brands if b.resource_mode == "SINGLE_RESOURCE"),
        "multi_resource_brands": sum(1 for b in brands if b.resource_mode == "MULTI_RESOURCE"),
        "total_pods": len(pods),
        "total_processes": len(processes),
        "total_brand_processes": len(brand_processes),
        "total_holidays": len(holidays),
        "pending_leaves": sum(1 for lv in leaves if lv.status == "PENDING"),
    }
    employee_names = {e.id: e.full_name for e in employees}
    return templates.TemplateResponse(
        request,
        "dashboard.html",
        {
            "active_nav": "dashboard",
            "stats": stats,
            "recent_leaves": leaves[:8],
            "employee_names": employee_names,
            "success": success,
            "error": error,
        },
    )


# ---------------------------------------------------------------------------
# Pods
# ---------------------------------------------------------------------------
@router.get("/pods", response_class=HTMLResponse)
def pods_page(
    request: Request,
    edit_id: int | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int | None = Query(default=None),
    success: str | None = Query(default=None),
    error: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    org = OrganizationService(db)
    eff_size = normalize_ui_page_size(page_size, DEFAULT_MASTER_PAGE_SIZE)
    pods, total_count = org.list_pods_paginated(page=page, page_size=eff_size)
    total_pages = compute_total_pages(total_count, eff_size)
    eff_page = clamp_ui_page(page, total_pages)
    if eff_page != page:
        pods, total_count = org.list_pods_paginated(page=eff_page, page_size=eff_size)
    pag = _build_pagination_ctx(
        base_url="/pods",
        page=eff_page,
        page_size=eff_size,
        total_count=total_count,
    )
    edit_pod = None
    if edit_id is not None:
        try:
            edit_pod = org.get_pod(edit_id)
        except DomainError as exc:
            error = str(exc)
    return templates.TemplateResponse(
        request,
        "pods/list.html",
        {
            "active_nav": "pods",
            "pods": pods,
            "pag": pag,
            "edit_pod": edit_pod,
            "success": success,
            "error": error,
        },
    )


@router.post("/pods")
def create_pod_form(
    name: str = Form(...),
    code: str = Form(...),
    description: str | None = Form(default=None),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    try:
        OrganizationService(db).create_pod(
            PodCreate(name=name.strip(), code=code.strip(), description=_opt_str(description))
        )
        return _redirect("/pods", success="Pod created successfully.")
    except (DomainError, ValidationError, ValueError) as exc:
        return _redirect("/pods", error=_friendly_error(exc))


@router.post("/pods/{pod_id}/update")
def update_pod_form(
    pod_id: int,
    name: str = Form(...),
    code: str = Form(...),
    description: str | None = Form(default=None),
    is_active: bool = Form(default=False),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    try:
        OrganizationService(db).update_pod(
            pod_id,
            PodUpdate(
                name=name.strip(),
                code=code.strip(),
                description=_opt_str(description),
                is_active=is_active,
            ),
        )
        return _redirect("/pods", success="Pod updated successfully.")
    except (DomainError, ValidationError, ValueError) as exc:
        return _redirect(f"/pods?edit_id={pod_id}", error=_friendly_error(exc))


@router.post("/pods/{pod_id}/deactivate")
def deactivate_pod_form(pod_id: int, db: Session = Depends(get_db)) -> RedirectResponse:
    try:
        OrganizationService(db).deactivate_pod(pod_id)
        return _redirect("/pods", success="Pod deactivated.")
    except DomainError as exc:
        return _redirect("/pods", error=str(exc))


# ---------------------------------------------------------------------------
# Brands
# ---------------------------------------------------------------------------
@router.get("/brands", response_class=HTMLResponse)
def brands_page(
    request: Request,
    pod_id: str | None = Query(default=None),
    edit_id: int | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int | None = Query(default=None),
    success: str | None = Query(default=None),
    error: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    org = OrganizationService(db)
    selected_pod_id = _opt_int(pod_id)
    eff_size = normalize_ui_page_size(page_size, DEFAULT_MASTER_PAGE_SIZE)
    pods = org.list_pods()
    brands, total_count = org.list_brands_paginated(
        pod_id=selected_pod_id, page=page, page_size=eff_size
    )
    total_pages = compute_total_pages(total_count, eff_size)
    eff_page = clamp_ui_page(page, total_pages)
    if eff_page != page:
        brands, total_count = org.list_brands_paginated(
            pod_id=selected_pod_id, page=eff_page, page_size=eff_size
        )
    pag = _build_pagination_ctx(
        base_url="/brands",
        page=eff_page,
        page_size=eff_size,
        total_count=total_count,
        extra_params={"pod_id": str(selected_pod_id)} if selected_pod_id is not None else {},
    )
    edit_brand = None
    if edit_id is not None:
        try:
            edit_brand = org.get_brand(edit_id)
        except DomainError as exc:
            error = str(exc)
    return templates.TemplateResponse(
        request,
        "brands/list.html",
        {
            "active_nav": "brands",
            "pods": pods,
            "brands": brands,
            "pag": pag,
            "pod_names": {p.id: p.name for p in pods},
            "selected_pod_id": selected_pod_id,
            "edit_brand": edit_brand,
            "success": success,
            "error": error,
        },
    )


@router.post("/brands")
def create_brand_form(
    pod_id: int = Form(...),
    name: str = Form(...),
    code: str = Form(...),
    resource_mode: str = Form(...),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    try:
        OrganizationService(db).create_brand(
            BrandCreate(
                pod_id=pod_id,
                name=name.strip(),
                code=code.strip(),
                resource_mode=resource_mode,  # type: ignore[arg-type]
            )
        )
        return _redirect("/brands", success="Brand created successfully.")
    except (DomainError, ValidationError, ValueError) as exc:
        return _redirect("/brands", error=_friendly_error(exc))


@router.post("/brands/{brand_id}/update")
def update_brand_form(
    brand_id: int,
    pod_id: int = Form(...),
    name: str = Form(...),
    code: str = Form(...),
    resource_mode: str = Form(...),
    is_active: bool = Form(default=False),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    try:
        OrganizationService(db).update_brand(
            brand_id,
            BrandUpdate(
                pod_id=pod_id,
                name=name.strip(),
                code=code.strip(),
                resource_mode=resource_mode,  # type: ignore[arg-type]
                is_active=is_active,
            ),
        )
        return _redirect("/brands", success="Brand updated successfully.")
    except (DomainError, ValidationError, ValueError) as exc:
        return _redirect(f"/brands?edit_id={brand_id}", error=_friendly_error(exc))


@router.post("/brands/{brand_id}/deactivate")
def deactivate_brand_form(brand_id: int, db: Session = Depends(get_db)) -> RedirectResponse:
    try:
        OrganizationService(db).deactivate_brand(brand_id)
        return _redirect("/brands", success="Brand deactivated.")
    except DomainError as exc:
        return _redirect("/brands", error=str(exc))


# ---------------------------------------------------------------------------
# Processes
# ---------------------------------------------------------------------------
@router.get("/processes", response_class=HTMLResponse)
def processes_page(
    request: Request,
    edit_id: int | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int | None = Query(default=None),
    success: str | None = Query(default=None),
    error: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    org = OrganizationService(db)
    eff_size = normalize_ui_page_size(page_size, DEFAULT_MASTER_PAGE_SIZE)
    processes, total_count = org.list_processes_paginated(page=page, page_size=eff_size)
    total_pages = compute_total_pages(total_count, eff_size)
    eff_page = clamp_ui_page(page, total_pages)
    if eff_page != page:
        processes, total_count = org.list_processes_paginated(page=eff_page, page_size=eff_size)
    pag = _build_pagination_ctx(
        base_url="/processes",
        page=eff_page,
        page_size=eff_size,
        total_count=total_count,
    )
    edit_process = None
    if edit_id is not None:
        try:
            edit_process = org.get_process(edit_id)
        except DomainError as exc:
            error = str(exc)
    return templates.TemplateResponse(
        request,
        "processes/list.html",
        {
            "active_nav": "processes",
            "processes": processes,
            "pag": pag,
            "edit_process": edit_process,
            "success": success,
            "error": error,
        },
    )


@router.post("/processes")
def create_process_form(
    name: str = Form(...),
    code: str = Form(...),
    description: str | None = Form(default=None),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    try:
        OrganizationService(db).create_process(
            ProcessCreate(name=name.strip(), code=code.strip(), description=_opt_str(description))
        )
        return _redirect("/processes", success="Process created successfully.")
    except (DomainError, ValidationError, ValueError) as exc:
        return _redirect("/processes", error=_friendly_error(exc))


@router.post("/processes/{process_id}/update")
def update_process_form(
    process_id: int,
    name: str = Form(...),
    code: str = Form(...),
    description: str | None = Form(default=None),
    is_active: bool = Form(default=False),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    try:
        OrganizationService(db).update_process(
            process_id,
            ProcessUpdate(
                name=name.strip(),
                code=code.strip(),
                description=_opt_str(description),
                is_active=is_active,
            ),
        )
        return _redirect("/processes", success="Process updated successfully.")
    except (DomainError, ValidationError, ValueError) as exc:
        return _redirect(f"/processes?edit_id={process_id}", error=_friendly_error(exc))


@router.post("/processes/{process_id}/deactivate")
def deactivate_process_form(process_id: int, db: Session = Depends(get_db)) -> RedirectResponse:
    try:
        OrganizationService(db).deactivate_process(process_id)
        return _redirect("/processes", success="Process deactivated.")
    except DomainError as exc:
        return _redirect("/processes", error=str(exc))


# ---------------------------------------------------------------------------
# Brand Processes
# ---------------------------------------------------------------------------
@router.get("/brand-processes", response_class=HTMLResponse)
def brand_processes_page(
    request: Request,
    brand_id: str | None = Query(default=None),
    process_id: str | None = Query(default=None),
    edit_id: int | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int | None = Query(default=None),
    success: str | None = Query(default=None),
    error: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    org = OrganizationService(db)
    sel_brand = _opt_int(brand_id)
    sel_proc = _opt_int(process_id)
    eff_size = normalize_ui_page_size(page_size, DEFAULT_MASTER_PAGE_SIZE)
    brands = org.list_brands()
    processes = org.list_processes()
    bps, total_count = org.list_brand_processes_paginated(
        brand_id=sel_brand, process_id=sel_proc, page=page, page_size=eff_size
    )
    total_pages = compute_total_pages(total_count, eff_size)
    eff_page = clamp_ui_page(page, total_pages)
    if eff_page != page:
        bps, total_count = org.list_brand_processes_paginated(
            brand_id=sel_brand, process_id=sel_proc, page=eff_page, page_size=eff_size
        )
    extra = {}
    if sel_brand is not None:
        extra["brand_id"] = str(sel_brand)
    if sel_proc is not None:
        extra["process_id"] = str(sel_proc)
    pag = _build_pagination_ctx(
        base_url="/brand-processes",
        page=eff_page,
        page_size=eff_size,
        total_count=total_count,
        extra_params=extra,
    )
    edit_bp = None
    if edit_id is not None:
        try:
            edit_bp = org.get_brand_process(edit_id)
        except DomainError as exc:
            error = str(exc)
    return templates.TemplateResponse(
        request,
        "brand_processes/list.html",
        {
            "active_nav": "brand_processes",
            "brands": brands,
            "processes": processes,
            "brand_processes": bps,
            "pag": pag,
            "brand_names": {b.id: b.name for b in brands},
            "process_names": {p.id: p.name for p in processes},
            "selected_brand_id": sel_brand,
            "selected_process_id": sel_proc,
            "edit_bp": edit_bp,
            "success": success,
            "error": error,
        },
    )


@router.post("/brand-processes")
def create_brand_process_form(
    brand_id: int = Form(...),
    process_id: int = Form(...),
    min_staff_required: int = Form(...),
    target_staff: str | None = Form(default=None),
    max_staff_allowed: str | None = Form(default=None),
    priority: int = Form(default=100),
    allow_multi_process_same_employee: bool = Form(default=False),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    try:
        OrganizationService(db).create_brand_process(
            BrandProcessCreate(
                brand_id=brand_id,
                process_id=process_id,
                min_staff_required=min_staff_required,
                target_staff=_opt_int(target_staff),
                max_staff_allowed=_opt_int(max_staff_allowed),
                priority=priority,
                allow_multi_process_same_employee=allow_multi_process_same_employee,
            )
        )
        return _redirect("/brand-processes", success="Brand-process mapping created.")
    except (DomainError, ValidationError, ValueError) as exc:
        return _redirect("/brand-processes", error=_friendly_error(exc))


@router.post("/brand-processes/{bp_id}/update")
def update_brand_process_form(
    bp_id: int,
    min_staff_required: int = Form(...),
    target_staff: str | None = Form(default=None),
    max_staff_allowed: str | None = Form(default=None),
    priority: int = Form(default=100),
    allow_multi_process_same_employee: bool = Form(default=False),
    is_active: bool = Form(default=False),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    try:
        OrganizationService(db).update_brand_process(
            bp_id,
            BrandProcessUpdate(
                min_staff_required=min_staff_required,
                target_staff=_opt_int(target_staff),
                max_staff_allowed=_opt_int(max_staff_allowed),
                priority=priority,
                allow_multi_process_same_employee=allow_multi_process_same_employee,
                is_active=is_active,
            ),
        )
        return _redirect("/brand-processes", success="Brand-process mapping updated.")
    except (DomainError, ValidationError, ValueError) as exc:
        return _redirect(f"/brand-processes?edit_id={bp_id}", error=_friendly_error(exc))


@router.post("/brand-processes/{bp_id}/deactivate")
def deactivate_brand_process_form(bp_id: int, db: Session = Depends(get_db)) -> RedirectResponse:
    try:
        OrganizationService(db).deactivate_brand_process(bp_id)
        return _redirect("/brand-processes", success="Brand-process mapping deactivated.")
    except DomainError as exc:
        return _redirect("/brand-processes", error=str(exc))


# ---------------------------------------------------------------------------
# Employees
# ---------------------------------------------------------------------------
@router.get("/employees", response_class=HTMLResponse)
def employees_page(
    request: Request,
    q: str | None = Query(default=None),
    pod_id: str | None = Query(default=None),
    active_only: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int | None = Query(default=None),
    success: str | None = Query(default=None),
    error: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    org = OrganizationService(db)
    emp_svc = EmployeeService(db)
    sel_pod = _opt_int(pod_id)
    eff_size = normalize_ui_page_size(page_size, DEFAULT_MASTER_PAGE_SIZE)
    pods = org.list_pods()
    employees, total_count = emp_svc.list_employees_paginated(
        pod_id=sel_pod, active_only=active_only, q=q, page=page, page_size=eff_size
    )
    total_pages = compute_total_pages(total_count, eff_size)
    eff_page = clamp_ui_page(page, total_pages)
    if eff_page != page:
        employees, total_count = emp_svc.list_employees_paginated(
            pod_id=sel_pod, active_only=active_only, q=q, page=eff_page, page_size=eff_size
        )
    extra = {}
    if q and q.strip():
        extra["q"] = q.strip()
    if sel_pod is not None:
        extra["pod_id"] = str(sel_pod)
    if active_only:
        extra["active_only"] = "true"
    pag = _build_pagination_ctx(
        base_url="/employees",
        page=eff_page,
        page_size=eff_size,
        total_count=total_count,
        extra_params=extra,
    )
    return templates.TemplateResponse(
        request,
        "employees/list.html",
        {
            "active_nav": "employees",
            "pods": pods,
            "pod_names": {p.id: p.name for p in pods},
            "employees": employees,
            "pag": pag,
            "q": q,
            "selected_pod_id": sel_pod,
            "active_only": active_only,
            "success": success,
            "error": error,
        },
    )


@router.post("/employees")
def create_employee_form(
    employee_code: str = Form(...),
    full_name: str = Form(...),
    email: str = Form(...),
    pod_id: str | None = Form(default=None),
    designation: str | None = Form(default=None),
    max_consecutive_work_days: int = Form(default=6),
    joined_on: str | None = Form(default=None),
    allow_cross_brand_same_day: bool = Form(default=False),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    try:
        emp = EmployeeService(db).create_employee(
            EmployeeCreate(
                employee_code=employee_code.strip(),
                full_name=full_name.strip(),
                email=email.strip(),
                pod_id=_opt_int(pod_id),
                designation=_opt_str(designation),
                max_consecutive_work_days=max_consecutive_work_days,
                joined_on=_opt_date(joined_on),
                allow_cross_brand_same_day=allow_cross_brand_same_day,
            )
        )
        return _redirect(f"/employees/{emp.id}", success="Employee created successfully.")
    except (DomainError, ValidationError, ValueError) as exc:
        return _redirect("/employees", error=_friendly_error(exc))


@router.get("/employees/{employee_id}", response_class=HTMLResponse)
def employee_detail_page(
    request: Request,
    employee_id: int,
    success: str | None = Query(default=None),
    error: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    org = OrganizationService(db)
    emp_svc = EmployeeService(db)
    try:
        employee = emp_svc.get_employee(employee_id)
    except DomainError as exc:
        return _redirect("/employees", error=str(exc))  # type: ignore[return-value]

    pods = org.list_pods()
    brands = org.list_brands()
    processes = org.list_processes()
    all_bps = org.list_brand_processes()
    brand_map = {b.id: b.name for b in brands}
    proc_map = {p.id: p.name for p in processes}
    bp_labels = {
        bp.id: f"{brand_map.get(bp.brand_id, bp.brand_id)} — {proc_map.get(bp.process_id, bp.process_id)}"
        for bp in all_bps
    }
    skills = emp_svc.list_skills(employee_id)
    weekly_offs = emp_svc.list_weekly_offs(employee_id)
    try:
        preference = emp_svc.get_preference(employee_id)
    except DomainError:
        preference = None

    return templates.TemplateResponse(
        request,
        "employees/detail.html",
        {
            "active_nav": "employees",
            "employee": employee,
            "pods": pods,
            "brands": brands,
            "all_brand_processes": all_bps,
            "bp_labels": bp_labels,
            "skills": skills,
            "weekly_offs": weekly_offs,
            "preference": preference,
            "weekdays": WEEKDAYS,
            "weekday_map": WEEKDAY_MAP,
            "success": success,
            "error": error,
        },
    )


@router.post("/employees/{employee_id}/update")
def update_employee_form(
    employee_id: int,
    employee_code: str = Form(...),
    full_name: str = Form(...),
    email: str = Form(...),
    pod_id: str | None = Form(default=None),
    designation: str | None = Form(default=None),
    max_consecutive_work_days: int = Form(default=6),
    allow_cross_brand_same_day: bool = Form(default=False),
    is_active: bool = Form(default=False),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    try:
        EmployeeService(db).update_employee(
            employee_id,
            EmployeeUpdate(
                employee_code=employee_code.strip(),
                full_name=full_name.strip(),
                email=email.strip(),
                pod_id=_opt_int(pod_id),
                designation=_opt_str(designation),
                max_consecutive_work_days=max_consecutive_work_days,
                allow_cross_brand_same_day=allow_cross_brand_same_day,
                is_active=is_active,
            ),
        )
        return _redirect(f"/employees/{employee_id}", success="Employee profile updated.")
    except (DomainError, ValidationError, ValueError) as exc:
        return _redirect(f"/employees/{employee_id}", error=_friendly_error(exc))


@router.post("/employees/{employee_id}/deactivate")
def deactivate_employee_form(employee_id: int, db: Session = Depends(get_db)) -> RedirectResponse:
    try:
        EmployeeService(db).deactivate_employee(employee_id)
        return _redirect("/employees", success="Employee deactivated.")
    except DomainError as exc:
        return _redirect("/employees", error=str(exc))


@router.post("/employees/{employee_id}/skills")
def add_employee_skill_form(
    employee_id: int,
    brand_process_id: int = Form(...),
    skill_rank: int = Form(default=1),
    is_primary: bool = Form(default=False),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    try:
        EmployeeService(db).assign_skill(
            employee_id,
            EmployeeSkillCreate(
                brand_process_id=brand_process_id,
                skill_rank=skill_rank,
                is_primary=is_primary,
            ),
        )
        return _redirect(f"/employees/{employee_id}", success="Skill assigned.")
    except (DomainError, ValidationError, ValueError) as exc:
        return _redirect(f"/employees/{employee_id}", error=_friendly_error(exc))


@router.post("/employees/{employee_id}/skills/{brand_process_id}/update")
def update_employee_skill_form(
    employee_id: int,
    brand_process_id: int,
    skill_rank: int = Form(...),
    is_primary: bool = Form(default=False),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    try:
        EmployeeService(db).update_skill(
            employee_id,
            brand_process_id,
            EmployeeSkillUpdate(skill_rank=skill_rank, is_primary=is_primary),
        )
        return _redirect(f"/employees/{employee_id}", success="Skill updated.")
    except (DomainError, ValidationError, ValueError) as exc:
        return _redirect(f"/employees/{employee_id}", error=_friendly_error(exc))


@router.post("/employees/{employee_id}/skills/{brand_process_id}/deactivate")
def deactivate_employee_skill_form(
    employee_id: int, brand_process_id: int, db: Session = Depends(get_db)
) -> RedirectResponse:
    try:
        EmployeeService(db).deactivate_skill(employee_id, brand_process_id)
        return _redirect(f"/employees/{employee_id}", success="Skill deactivated.")
    except DomainError as exc:
        return _redirect(f"/employees/{employee_id}", error=str(exc))


@router.post("/employees/{employee_id}/weekly-offs")
def add_weekly_off_form(
    employee_id: int,
    day_of_week: int = Form(...),
    effective_from: str = Form(...),
    effective_to: str | None = Form(default=None),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    try:
        EmployeeService(db).add_weekly_off(
            employee_id,
            WeeklyOffCreate(
                day_of_week=day_of_week,
                effective_from=date.fromisoformat(effective_from),
                effective_to=_opt_date(effective_to),
            ),
        )
        return _redirect(f"/employees/{employee_id}", success="Weekly off added.")
    except (DomainError, ValidationError, ValueError) as exc:
        return _redirect(f"/employees/{employee_id}", error=_friendly_error(exc))


@router.post("/employees/{employee_id}/weekly-offs/{weekly_off_id}/delete")
def delete_weekly_off_form(
    employee_id: int, weekly_off_id: int, db: Session = Depends(get_db)
) -> RedirectResponse:
    try:
        EmployeeService(db).delete_weekly_off(employee_id, weekly_off_id)
        return _redirect(f"/employees/{employee_id}", success="Weekly off removed.")
    except DomainError as exc:
        return _redirect(f"/employees/{employee_id}", error=str(exc))


@router.post("/employees/{employee_id}/preferences")
def upsert_preferences_form(
    employee_id: int,
    preferred_brand_id: str | None = Form(default=None),
    preferred_off_day: str | None = Form(default=None),
    max_work_days_per_week_pref: str | None = Form(default=None),
    notes: str | None = Form(default=None),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    try:
        EmployeeService(db).upsert_preference(
            employee_id,
            EmployeePreferenceUpsert(
                preferred_brand_id=_opt_int(preferred_brand_id),
                preferred_off_day=_opt_int(preferred_off_day),
                max_work_days_per_week_pref=_opt_int(max_work_days_per_week_pref),
                notes=_opt_str(notes),
            ),
        )
        return _redirect(f"/employees/{employee_id}", success="Preferences saved.")
    except (DomainError, ValidationError, ValueError) as exc:
        return _redirect(f"/employees/{employee_id}", error=_friendly_error(exc))


# ---------------------------------------------------------------------------
# Calendar
# ---------------------------------------------------------------------------
@router.get("/calendar", response_class=HTMLResponse)
def calendar_page(
    request: Request,
    brand_id: str | None = Query(default=None),
    brand_process_id: str | None = Query(default=None),
    success: str | None = Query(default=None),
    error: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    org = OrganizationService(db)
    cal = CalendarService(db)

    brands = org.list_brands()
    processes = org.list_processes()
    brand_processes = org.list_brand_processes()
    holidays = cal.list_holidays()

    sel_brand_id = _opt_int(brand_id) or (brands[0].id if brands else None)
    sel_bp_id = _opt_int(brand_process_id) or (brand_processes[0].id if brand_processes else None)

    brand_map = {b.id: b.name for b in brands}
    proc_map = {p.id: p.name for p in processes}
    bp_labels = {
        bp.id: f"{brand_map.get(bp.brand_id, bp.brand_id)} — {proc_map.get(bp.process_id, bp.process_id)}"
        for bp in brand_processes
    }

    brand_policies = cal.list_brand_holiday_policies(sel_brand_id) if sel_brand_id else []
    operating_days_map = (
        {od.day_of_week: od for od in cal.list_operating_days(sel_bp_id)}
        if sel_bp_id
        else {}
    )

    effective_holidays = []
    if sel_bp_id:
        for h in holidays:
            eff = cal.resolve_holiday_policy(sel_bp_id, h.holiday_date)
            effective_holidays.append(
                {
                    "holiday_id": h.id,
                    "holiday_date": h.holiday_date,
                    "holiday_name": h.name,
                    "policy_type": eff.policy_type,
                    "source": eff.source,
                }
            )

    return templates.TemplateResponse(
        request,
        "calendar/index.html",
        {
            "active_nav": "calendar",
            "brands": brands,
            "brand_processes": brand_processes,
            "bp_labels": bp_labels,
            "holidays": holidays,
            "holiday_map": {h.id: h for h in holidays},
            "selected_brand_id": sel_brand_id,
            "selected_bp_id": sel_bp_id,
            "brand_policies": brand_policies,
            "operating_days_map": operating_days_map,
            "effective_holidays": effective_holidays,
            "weekdays": WEEKDAYS,
            "success": success,
            "error": error,
        },
    )


@router.post("/calendar/holidays")
def create_holiday_form(
    holiday_date: str = Form(...),
    name: str = Form(...),
    description: str | None = Form(default=None),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    try:
        CalendarService(db).create_holiday(
            PublicHolidayCreate(
                holiday_date=date.fromisoformat(holiday_date),
                name=name.strip(),
                description=_opt_str(description),
            )
        )
        return _redirect("/calendar", success="Public holiday added.")
    except (DomainError, ValidationError, ValueError) as exc:
        return _redirect("/calendar", error=_friendly_error(exc))


@router.post("/calendar/holidays/{holiday_id}/delete")
def delete_holiday_form(holiday_id: int, db: Session = Depends(get_db)) -> RedirectResponse:
    try:
        CalendarService(db).delete_holiday(holiday_id)
        return _redirect("/calendar", success="Public holiday deleted.")
    except DomainError as exc:
        return _redirect("/calendar", error=str(exc))


@router.post("/calendar/brand-holiday-policies")
def upsert_brand_holiday_policy_form(
    brand_id: int = Form(...),
    holiday_id: int = Form(...),
    policy_type: str = Form(...),
    reduced_min_staff: str | None = Form(default=None),
    reduced_max_staff: str | None = Form(default=None),
    redirect_bp_id: str | None = Form(default=None),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    target = f"/calendar?brand_id={brand_id}&brand_process_id={redirect_bp_id or ''}"
    try:
        CalendarService(db).upsert_brand_holiday_policy(
            brand_id,
            holiday_id,
            HolidayPolicyUpsert(
                policy_type=policy_type,  # type: ignore[arg-type]
                reduced_min_staff=_opt_int(reduced_min_staff),
                reduced_max_staff=_opt_int(reduced_max_staff),
            ),
        )
        return _redirect(target, success="Brand holiday policy saved.")
    except (DomainError, ValidationError, ValueError) as exc:
        return _redirect(target, error=_friendly_error(exc))


@router.post("/calendar/brand-holiday-policies/{brand_id}/{holiday_id}/delete")
def delete_brand_holiday_policy_form(
    brand_id: int,
    holiday_id: int,
    redirect_bp_id: str | None = Form(default=None),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    target = f"/calendar?brand_id={brand_id}&brand_process_id={redirect_bp_id or ''}"
    try:
        CalendarService(db).delete_brand_holiday_policy(brand_id, holiday_id)
        return _redirect(target, success="Brand holiday policy removed.")
    except DomainError as exc:
        return _redirect(target, error=str(exc))


@router.post("/calendar/brand-processes/{brand_process_id}/operating-days/{day_of_week}")
def update_operating_day_form(
    brand_process_id: int,
    day_of_week: int,
    is_operating: bool = Form(default=False),
    min_staff_override: str | None = Form(default=None),
    max_staff_override: str | None = Form(default=None),
    redirect_brand_id: str | None = Form(default=None),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    target = f"/calendar?brand_id={redirect_brand_id or ''}&brand_process_id={brand_process_id}"
    try:
        CalendarService(db).upsert_operating_day(
            brand_process_id,
            day_of_week,
            OperatingDayUpsert(
                is_operating=is_operating,
                min_staff_override=_opt_int(min_staff_override),
                max_staff_override=_opt_int(max_staff_override),
            ),
        )
        return _redirect(target, success=f"Updated {WEEKDAY_MAP.get(day_of_week, '')} schedule.")
    except (DomainError, ValidationError, ValueError) as exc:
        return _redirect(target, error=_friendly_error(exc))


@router.post("/calendar/bp-holiday-policies")
def upsert_bp_holiday_policy_form(
    brand_process_id: int = Form(...),
    holiday_id: int = Form(...),
    policy_type: str = Form(...),
    reduced_min_staff: str | None = Form(default=None),
    reduced_max_staff: str | None = Form(default=None),
    redirect_brand_id: str | None = Form(default=None),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    target = f"/calendar?brand_id={redirect_brand_id or ''}&brand_process_id={brand_process_id}"
    try:
        CalendarService(db).upsert_bp_holiday_policy(
            brand_process_id,
            holiday_id,
            HolidayPolicyUpsert(
                policy_type=policy_type,  # type: ignore[arg-type]
                reduced_min_staff=_opt_int(reduced_min_staff),
                reduced_max_staff=_opt_int(reduced_max_staff),
            ),
        )
        return _redirect(target, success="Process holiday override saved.")
    except (DomainError, ValidationError, ValueError) as exc:
        return _redirect(target, error=_friendly_error(exc))


@router.post("/calendar/bp-holiday-policies/{brand_process_id}/{holiday_id}/delete")
def delete_bp_holiday_policy_form(
    brand_process_id: int,
    holiday_id: int,
    redirect_brand_id: str | None = Form(default=None),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    target = f"/calendar?brand_id={redirect_brand_id or ''}&brand_process_id={brand_process_id}"
    try:
        CalendarService(db).delete_bp_holiday_policy(brand_process_id, holiday_id)
        return _redirect(target, success="Process holiday override cleared.")
    except DomainError as exc:
        return _redirect(target, error=str(exc))


# ---------------------------------------------------------------------------
# Leave Management
# ---------------------------------------------------------------------------
@router.get("/leaves", response_class=HTMLResponse)
def leaves_page(
    request: Request,
    status_filter: str | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int | None = Query(default=None),
    success: str | None = Query(default=None),
    error: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    emp_svc = EmployeeService(db)
    leave_svc = LeaveService(db)
    sel_status = _opt_str(status_filter)
    eff_size = normalize_ui_page_size(page_size, DEFAULT_MASTER_PAGE_SIZE)
    employees = emp_svc.list_employees()
    leaves, total_count = leave_svc.list_leaves_paginated(
        status=sel_status, page=page, page_size=eff_size
    )
    total_pages = compute_total_pages(total_count, eff_size)
    eff_page = clamp_ui_page(page, total_pages)
    if eff_page != page:
        leaves, total_count = leave_svc.list_leaves_paginated(
            status=sel_status, page=eff_page, page_size=eff_size
        )
    pag = _build_pagination_ctx(
        base_url="/leaves",
        page=eff_page,
        page_size=eff_size,
        total_count=total_count,
        extra_params={"status": sel_status} if sel_status else {},
    )
    return templates.TemplateResponse(
        request,
        "leaves/list.html",
        {
            "active_nav": "leaves",
            "employees": employees,
            "employee_names": {e.id: e.full_name for e in employees},
            "leaves": leaves,
            "pag": pag,
            "selected_status": sel_status,
            "success": success,
            "error": error,
        },
    )


@router.post("/leaves")
def create_leave_form(
    employee_id: int = Form(...),
    leave_type: str = Form(...),
    start_date: str = Form(...),
    end_date: str = Form(...),
    reason: str | None = Form(default=None),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    try:
        LeaveService(db).create_leave(
            LeaveRequestCreate(
                employee_id=employee_id,
                leave_type=leave_type,  # type: ignore[arg-type]
                start_date=date.fromisoformat(start_date),
                end_date=date.fromisoformat(end_date),
                reason=_opt_str(reason),
            )
        )
        return _redirect("/leaves", success="Leave request submitted.")
    except (DomainError, ValidationError, ValueError) as exc:
        return _redirect("/leaves", error=_friendly_error(exc))


@router.post("/leaves/{leave_id}/approve")
def approve_leave_form(
    leave_id: int,
    decided_by: str = Form(default="Operations Manager"),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    try:
        LeaveService(db).approve_leave(leave_id, LeaveDecision(decided_by=decided_by))
        return _redirect("/leaves", success="Leave request approved.")
    except (DomainError, ValidationError) as exc:
        return _redirect("/leaves", error=_friendly_error(exc))


@router.post("/leaves/{leave_id}/reject")
def reject_leave_form(
    leave_id: int,
    decided_by: str = Form(default="Operations Manager"),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    try:
        LeaveService(db).reject_leave(leave_id, LeaveDecision(decided_by=decided_by))
        return _redirect("/leaves", success="Leave request rejected.")
    except (DomainError, ValidationError) as exc:
        return _redirect("/leaves", error=_friendly_error(exc))


@router.post("/leaves/{leave_id}/cancel")
def cancel_leave_form(
    leave_id: int,
    decided_by: str = Form(default="Operations Manager"),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    try:
        LeaveService(db).cancel_leave(leave_id, LeaveDecision(decided_by=decided_by))
        return _redirect("/leaves", success="Leave request cancelled.")
    except (DomainError, ValidationError) as exc:
        return _redirect("/leaves", error=_friendly_error(exc))


# ---------------------------------------------------------------------------
# Roster Management
# ---------------------------------------------------------------------------
MONTHS: list[tuple[int, str]] = [
    (1, "January"),
    (2, "February"),
    (3, "March"),
    (4, "April"),
    (5, "May"),
    (6, "June"),
    (7, "July"),
    (8, "August"),
    (9, "September"),
    (10, "October"),
    (11, "November"),
    (12, "December"),
]


def _roster_filter_path(
    roster_id: int,
    pod_id: str | None = None,
    brand_id: str | None = None,
    bp_id: str | None = None,
    emp_id: str | None = None,
    a_page: str | None = None,
    a_page_size: str | None = None,
    c_page: str | None = None,
    c_page_size: str | None = None,
    tab: str | None = None,
) -> str:
    params = {}
    if _opt_int(pod_id) is not None:
        params["pod_id"] = str(_opt_int(pod_id))
    if _opt_int(brand_id) is not None:
        params["brand_id"] = str(_opt_int(brand_id))
    if _opt_int(bp_id) is not None:
        params["brand_process_id"] = str(_opt_int(bp_id))
    if _opt_int(emp_id) is not None:
        params["employee_id"] = str(_opt_int(emp_id))
    if _opt_int(a_page) is not None:
        params["a_page"] = str(_opt_int(a_page))
    if _opt_int(a_page_size) is not None:
        params["a_page_size"] = str(_opt_int(a_page_size))
    if _opt_int(c_page) is not None:
        params["c_page"] = str(_opt_int(c_page))
    if _opt_int(c_page_size) is not None:
        params["c_page_size"] = str(_opt_int(c_page_size))
    if tab in ("assignments", "conflicts"):
        params["tab"] = tab
    qs = urlencode(params)
    return f"/rosters/{roster_id}?{qs}" if qs else f"/rosters/{roster_id}"


@router.get("/rosters", response_class=HTMLResponse)
def rosters_page(
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int | None = Query(default=None),
    success: str | None = Query(default=None),
    error: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    svc = RosterService(db)
    eff_size = normalize_ui_page_size(page_size, DEFAULT_ROSTER_LIST_PAGE_SIZE)
    rosters, total_count = svc.list_rosters_paginated(page=page, page_size=eff_size)
    total_pages = compute_total_pages(total_count, eff_size)
    eff_page = clamp_ui_page(page, total_pages)
    if eff_page != page:
        rosters, total_count = svc.list_rosters_paginated(page=eff_page, page_size=eff_size)
    pag = _build_pagination_ctx(
        base_url="/rosters",
        page=eff_page,
        page_size=eff_size,
        total_count=total_count,
    )
    roster_rows = []
    for r in rosters:
        assignment_count, error_count, warning_count = svc.get_roster_detail_counts(r.id)
        roster_rows.append(
            {
                "roster": r,
                "assignment_count": assignment_count,
                "error_count": error_count,
                "warning_count": warning_count,
            }
        )
    today = date.today()
    return templates.TemplateResponse(
        request,
        "rosters/list.html",
        {
            "active_nav": "rosters",
            "roster_rows": roster_rows,
            "pag": pag,
            "months": MONTHS,
            "default_year": today.year,
            "default_month": today.month,
            "success": success,
            "error": error,
        },
    )


@router.post("/rosters/generate")
def generate_roster_form(
    year: int = Form(...),
    month: int = Form(...),
    regenerate: bool = Form(default=False),
    generated_by: str | None = Form(default=None),
    notes: str | None = Form(default=None),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    try:
        roster = RosterService(db).generate_monthly_roster(
            RosterGenerateRequest(
                year=year,
                month=month,
                regenerate=regenerate,
                generated_by=_opt_str(generated_by),
                notes=_opt_str(notes),
            )
        )
        return _redirect(
            f"/rosters/{roster.id}",
            success=f"Generated {roster.year}-{roster.month:02d} draft roster (v{roster.version}).",
        )
    except (DomainError, ValidationError, ValueError) as exc:
        return _redirect("/rosters", error=_friendly_error(exc))


@router.get("/rosters/{roster_id}", response_class=HTMLResponse)
def roster_detail_page(
    request: Request,
    roster_id: int,
    pod_id: str | None = Query(default=None),
    brand_id: str | None = Query(default=None),
    brand_process_id: str | None = Query(default=None),
    employee_id: str | None = Query(default=None),
    a_page: int = Query(default=1, ge=1),
    a_page_size: int | None = Query(default=None),
    c_page: int = Query(default=1, ge=1),
    c_page_size: int | None = Query(default=None),
    tab: str = Query(default="assignments"),
    success: str | None = Query(default=None),
    error: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    svc = RosterService(db)
    org = OrganizationService(db)
    emp_svc = EmployeeService(db)

    try:
        roster = svc.get_roster(roster_id)
    except DomainError as exc:
        return _redirect("/rosters", error=str(exc))  # type: ignore[return-value]

    sel_pod = _opt_int(pod_id)
    sel_brand = _opt_int(brand_id)
    sel_bp = _opt_int(brand_process_id)
    sel_emp = _opt_int(employee_id)
    active_tab = tab if tab in ("assignments", "conflicts") else "assignments"

    a_eff_size = normalize_ui_page_size(a_page_size, DEFAULT_ROSTER_DETAIL_PAGE_SIZE)
    c_eff_size = normalize_ui_page_size(c_page_size, DEFAULT_ROSTER_DETAIL_PAGE_SIZE)

    assignment_count, error_count, warning_count = svc.get_roster_detail_counts(roster_id)

    assignments, a_total = svc.list_assignments_paginated(
        roster_id,
        pod_id=sel_pod,
        brand_id=sel_brand,
        brand_process_id=sel_bp,
        employee_id=sel_emp,
        page=a_page,
        page_size=a_eff_size,
    )
    a_total_pages = compute_total_pages(a_total, a_eff_size)
    a_eff_page = clamp_ui_page(a_page, a_total_pages)
    if a_eff_page != a_page:
        assignments, a_total = svc.list_assignments_paginated(
            roster_id,
            pod_id=sel_pod,
            brand_id=sel_brand,
            brand_process_id=sel_bp,
            employee_id=sel_emp,
            page=a_eff_page,
            page_size=a_eff_size,
        )

    conflicts, c_total = svc.list_conflicts_paginated(
        roster_id, page=c_page, page_size=c_eff_size
    )
    c_total_pages = compute_total_pages(c_total, c_eff_size)
    c_eff_page = clamp_ui_page(c_page, c_total_pages)
    if c_eff_page != c_page:
        conflicts, c_total = svc.list_conflicts_paginated(
            roster_id, page=c_eff_page, page_size=c_eff_size
        )

    shared_filters: dict[str, str] = {}
    if sel_pod is not None:
        shared_filters["pod_id"] = str(sel_pod)
    if sel_brand is not None:
        shared_filters["brand_id"] = str(sel_brand)
    if sel_bp is not None:
        shared_filters["brand_process_id"] = str(sel_bp)
    if sel_emp is not None:
        shared_filters["employee_id"] = str(sel_emp)

    a_pag = _build_pagination_ctx(
        base_url=f"/rosters/{roster_id}",
        page=a_eff_page,
        page_size=a_eff_size,
        total_count=a_total,
        extra_params={
            **shared_filters,
            "c_page": str(c_eff_page),
            "c_page_size": str(c_eff_size),
            "tab": "assignments",
        },
        page_param="a_page",
        size_param="a_page_size",
    )
    c_pag = _build_pagination_ctx(
        base_url=f"/rosters/{roster_id}",
        page=c_eff_page,
        page_size=c_eff_size,
        total_count=c_total,
        extra_params={
            **shared_filters,
            "a_page": str(a_eff_page),
            "a_page_size": str(a_eff_size),
            "tab": "conflicts",
        },
        page_param="c_page",
        size_param="c_page_size",
    )

    pods = org.list_pods()
    brands = org.list_brands()
    processes = org.list_processes()
    brand_processes = org.list_brand_processes()
    employees = emp_svc.list_employees()

    pod_names = {p.id: p.name for p in pods}
    brand_names = {b.id: b.name for b in brands}
    brand_pod_map = {b.id: b.pod_id for b in brands}
    process_names = {p.id: p.name for p in processes}

    bp_labels = {}
    bp_meta = {}
    bp_process_names = {}
    for bp in brand_processes:
        b_name = brand_names.get(bp.brand_id, str(bp.brand_id))
        p_name = process_names.get(bp.process_id, str(bp.process_id))
        p_id = brand_pod_map.get(bp.brand_id)
        pod_name = pod_names.get(p_id, "—") if p_id else "—"
        bp_labels[bp.id] = f"{b_name} — {p_name}"
        bp_process_names[bp.id] = p_name
        bp_meta[bp.id] = {
            "pod_name": pod_name,
            "brand_name": b_name,
            "process_name": p_name,
        }

    _, days_in_month = calendar.monthrange(roster.year, roster.month)
    period_start = date(roster.year, roster.month, 1).isoformat()
    period_end = date(roster.year, roster.month, days_in_month).isoformat()
    version_history = svc.list_rosters_for_period(roster.year, roster.month)

    return templates.TemplateResponse(
        request,
        "rosters/detail.html",
        {
            "active_nav": "rosters",
            "roster": roster,
            "is_editable": roster.status == "DRAFT",
            "version_history": version_history,
            "assignment_count": assignment_count,
            "error_count": error_count,
            "warning_count": warning_count,
            "assignments": assignments,
            "conflicts": conflicts,
            "a_pag": a_pag,
            "c_pag": c_pag,
            "a_total": a_total,
            "c_total": c_total,
            "active_tab": active_tab,
            "pods": pods,
            "brands": brands,
            "brand_processes": brand_processes,
            "employees": employees,
            "brand_names": brand_names,
            "employee_names": {e.id: e.full_name for e in employees},
            "bp_labels": bp_labels,
            "bp_meta": bp_meta,
            "bp_process_names": bp_process_names,
            "selected_pod_id": sel_pod,
            "selected_brand_id": sel_brand,
            "selected_bp_id": sel_bp,
            "selected_emp_id": sel_emp,
            "period_start": period_start,
            "period_end": period_end,
            "success": success,
            "error": error,
        },
    )


@router.post("/rosters/{roster_id}/assignments")
def add_roster_assignment_form(
    roster_id: int,
    assignment_date: str = Form(...),
    brand_process_id: int = Form(...),
    employee_id: int = Form(...),
    notes: str | None = Form(default=None),
    filter_pod_id: str | None = Form(default=None),
    filter_brand_id: str | None = Form(default=None),
    filter_bp_id: str | None = Form(default=None),
    filter_emp_id: str | None = Form(default=None),
    a_page: str | None = Form(default=None),
    a_page_size: str | None = Form(default=None),
    c_page: str | None = Form(default=None),
    c_page_size: str | None = Form(default=None),
    tab: str | None = Form(default=None),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    target = _roster_filter_path(
        roster_id,
        filter_pod_id,
        filter_brand_id,
        filter_bp_id,
        filter_emp_id,
        a_page,
        a_page_size,
        c_page,
        c_page_size,
        tab,
    )
    try:
        RosterService(db).add_assignment(
            roster_id,
            RosterAssignmentCreate(
                assignment_date=date.fromisoformat(assignment_date),
                brand_process_id=brand_process_id,
                employee_id=employee_id,
                notes=_opt_str(notes),
            ),
        )
        return _redirect(target, success="Assignment added and roster revalidated.")
    except (DomainError, ValidationError, ValueError) as exc:
        return _redirect(target, error=_friendly_error(exc))


@router.post("/rosters/{roster_id}/assignments/{assignment_id}/replace")
def replace_roster_assignment_form(
    roster_id: int,
    assignment_id: int,
    employee_id: int = Form(...),
    notes: str | None = Form(default=None),
    filter_pod_id: str | None = Form(default=None),
    filter_brand_id: str | None = Form(default=None),
    filter_bp_id: str | None = Form(default=None),
    filter_emp_id: str | None = Form(default=None),
    a_page: str | None = Form(default=None),
    a_page_size: str | None = Form(default=None),
    c_page: str | None = Form(default=None),
    c_page_size: str | None = Form(default=None),
    tab: str | None = Form(default=None),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    target = _roster_filter_path(
        roster_id,
        filter_pod_id,
        filter_brand_id,
        filter_bp_id,
        filter_emp_id,
        a_page,
        a_page_size,
        c_page,
        c_page_size,
        tab,
    )
    try:
        RosterService(db).replace_assignment_employee(
            roster_id,
            assignment_id,
            RosterAssignmentReplace(employee_id=employee_id, notes=_opt_str(notes)),
        )
        return _redirect(target, success="Assignment updated and roster revalidated.")
    except (DomainError, ValidationError, ValueError) as exc:
        return _redirect(target, error=_friendly_error(exc))


@router.post("/rosters/{roster_id}/assignments/{assignment_id}/delete")
def delete_roster_assignment_form(
    roster_id: int,
    assignment_id: int,
    filter_pod_id: str | None = Form(default=None),
    filter_brand_id: str | None = Form(default=None),
    filter_bp_id: str | None = Form(default=None),
    filter_emp_id: str | None = Form(default=None),
    a_page: str | None = Form(default=None),
    a_page_size: str | None = Form(default=None),
    c_page: str | None = Form(default=None),
    c_page_size: str | None = Form(default=None),
    tab: str | None = Form(default=None),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    target = _roster_filter_path(
        roster_id,
        filter_pod_id,
        filter_brand_id,
        filter_bp_id,
        filter_emp_id,
        a_page,
        a_page_size,
        c_page,
        c_page_size,
        tab,
    )
    try:
        RosterService(db).remove_assignment(roster_id, assignment_id)
        return _redirect(target, success="Assignment removed and roster revalidated.")
    except (DomainError, ValidationError, ValueError) as exc:
        return _redirect(target, error=_friendly_error(exc))


@router.post("/rosters/{roster_id}/publish")
def publish_roster_form(
    roster_id: int,
    published_by: str = Form(default="Operations Manager"),
    filter_pod_id: str | None = Form(default=None),
    filter_brand_id: str | None = Form(default=None),
    filter_bp_id: str | None = Form(default=None),
    filter_emp_id: str | None = Form(default=None),
    a_page: str | None = Form(default=None),
    a_page_size: str | None = Form(default=None),
    c_page: str | None = Form(default=None),
    c_page_size: str | None = Form(default=None),
    tab: str | None = Form(default=None),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    target = _roster_filter_path(
        roster_id,
        filter_pod_id,
        filter_brand_id,
        filter_bp_id,
        filter_emp_id,
        a_page,
        a_page_size,
        c_page,
        c_page_size,
        tab,
    )
    try:
        RosterService(db).publish_roster(
            roster_id,
            RosterPublishRequest(published_by=_opt_str(published_by) or "Operations Manager"),
        )
        return _redirect(target, success="Roster published successfully.")
    except (DomainError, ValidationError, ValueError) as exc:
        return _redirect(target, error=_friendly_error(exc))


@router.post("/rosters/{roster_id}/repair")
def repair_roster_form(
    roster_id: int,
    filter_pod_id: str | None = Form(default=None),
    filter_brand_id: str | None = Form(default=None),
    filter_bp_id: str | None = Form(default=None),
    filter_emp_id: str | None = Form(default=None),
    a_page: str | None = Form(default=None),
    a_page_size: str | None = Form(default=None),
    c_page: str | None = Form(default=None),
    c_page_size: str | None = Form(default=None),
    tab: str | None = Form(default=None),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    target = _roster_filter_path(
        roster_id,
        filter_pod_id,
        filter_brand_id,
        filter_bp_id,
        filter_emp_id,
        a_page,
        a_page_size,
        c_page,
        c_page_size,
        tab,
    )
    try:
        res = RosterService(db).repair_draft_roster(roster_id)
        return _redirect(
            target,
            success=(
                f"Auto-repair applied {res.repairs_applied} fix(es): "
                f"errors {res.before_errors} -> {res.after_errors}."
            ),
        )
    except (DomainError, ValidationError, ValueError) as exc:
        return _redirect(target, error=_friendly_error(exc))
