# SmartRoster — Development Plan

## 1. Implementation Phases

### Phase 1: Project Skeleton, Database & Migrations
- **Scope:**
  - Initialize Python 3.12+ project structure (`pyproject.toml`, `src/smartroster/`, `tests/`).
  - Configure `config.py` (Pydantic Settings, including `DEFAULT_HOLIDAY_POLICY = "CLOSED"`) and `database.py` (SQLAlchemy 2.0 engine & session).
  - Implement all SQLAlchemy 2.0 ORM models (`pods`, `brands`, `processes`, `brand_processes`, `brand_process_operating_days`, `public_holidays`, `brand_holiday_policies`, `brand_process_holiday_policies`, `employees`, `employee_brand_processes`, `employee_weekly_offs`, `employee_preferences`, `leave_requests`, `rosters`, `roster_assignments`, `roster_conflicts`).
  - Initialize Alembic and create the initial migration.
  - Create a deterministic seed script for 30+ employees, multiple pods, single-resource & multi-resource brands, processes, holidays, brand & process holiday overrides, and sample leaves.
- **Dependencies:** Approved Phase 0 docs.
- **Testing Checkpoint 1:**
  - `alembic upgrade head` succeeds cleanly on PostgreSQL.
  - Seed script populates 30+ employees without constraint errors.
  - Integration tests verify foreign keys, unique constraints, and check constraints (including `max_staff_override >= min_staff_override` and nullable `roster_conflicts.brand_id`).

### Phase 2: Core Domain Repositories, Schemas & Master Data CRUD
- **Scope:**
  - Implement Pydantic v2 schemas and SQLAlchemy repositories for Pods, Brands, Processes, Brand-Processes (`target_staff`, `min_staff_required`, `max_staff_allowed`), Operating Days, Public Holidays, Brand & Process Holiday Policies, Employees (`allow_cross_brand_same_day`), Skills, Weekly Offs (multiple days & effective dates), Preferences, and Leave Requests.
  - Implement service layer (`OrganizationService`, `CalendarService`, `EmployeeService`, `LeaveService`).
  - Build FastAPI routers and Bootstrap 5 + Jinja2 management pages for configuring master data and approving/rejecting leaves.
- **Dependencies:** Phase 1.
- **Testing Checkpoint 2:**
  - Pytest integration & API tests for CRUD operations, multi-brand/multi-process employee mapping, hierarchical holiday policy resolution, and leave approval workflows.

### Phase 3: Deterministic Scheduling Engine & Independent Validation Engine
- **Scope:**
  - Implement pure Python `engine/types.py`, `engine/scheduler.py`, and `engine/validator.py` with zero FastAPI/SQLAlchemy coupling.
  - Implement constrained-first demand ordering with scarcity preservation, tie-breakers (`priority`, workload fairness, `employee.id`), `target_staff` top-up, prior-month consecutive working-day carryover, configurable cross-brand scheduling, hierarchical holiday resolution with `CLOSED` fallback, multiple/effective-dated weekly offs, and employee-level vs. brand-level conflict emission.
- **Dependencies:** Phase 1 (domain types aligned with DB schema).
- **Testing Checkpoint 3:**
  - Comprehensive Pytest unit test suite covering:
    - Determinism (identical inputs -> identical outputs).
    - Constrained-first ordering & scarce-resource preservation.
    - Prior-month consecutive working-day carryover across month boundaries.
    - Single-resource vs. multi-resource brand enforcement.
    - Cross-brand scheduling blocked by default and allowed when `allow_cross_brand_same_day = True`.
    - Approved leave overriding normal availability & multiple/effective-dated weekly offs.
    - Hierarchical holiday policies (process override > brand default > `CLOSED` fallback).
    - Explicit `UNDER_COVERAGE` / conflict generation when staff is insufficient (never silently invalid).
    - Performance benchmark with 30+ employees over a 31-day month (< 3s).

### Phase 4: Roster Lifecycle, Manual Editing & Web UI
- **Scope:**
  - Implement `RosterService` integrating repositories, `SchedulingEngine`, and `ValidationEngine` for company-wide roster generation and prior-month history loading.
  - Implement draft/published versioning (`parent_roster_id` cloning when editing a published roster, publish gate rejecting `ERROR` conflicts).
  - Build FastAPI routes and Bootstrap 5 + Jinja2 + vanilla JS UI for:
    - Company-wide monthly roster generation trigger.
    - Interactive monthly roster matrix/calendar view with pod, brand, process, and employee filters.
    - Manual assignment editing (add/remove/reassign) with instant revalidation.
    - Conflict & coverage gap panel showing date, brand (if applicable), process, and reason.
    - Manager Publish / Approve workflow.
- **Dependencies:** Phase 2 & Phase 3.
- **Testing Checkpoint 4:**
  - End-to-end API & service tests covering: generate company-wide -> view filtered by pod -> detect gaps -> manual edit -> auto-revalidate -> publish blocked on error -> resolve conflict -> publish succeeds -> edit published creates new draft without mutating published roster.

### Phase 5: Hardening, Edge-Case QA & Polish
- **Scope:**
  - Edge-case testing (leap years, 28/29/30/31-day months, all-closed holidays, 100% leave scenarios, cross-month consecutive work-day boundaries).
  - UI usability polish and full regression testing.
- **Dependencies:** Phase 4.
- **Testing Checkpoint 5:**
  - Full `pytest` suite passes with high coverage on `engine/` and `services/`.

### Phase 6: Deployment, GitHub Documentation, Public Demo & Assessment Submission
- **Scope:**
  - **Deployment:** Finalize production/demo configuration (`Dockerfile` / `docker-compose.yml` for app + PostgreSQL, `.env.example`, startup migration command `alembic upgrade head && uvicorn smartroster.main:app`).
  - **GitHub Documentation:** Write comprehensive `README.md` (project overview, architecture summary, ERD/database setup, local setup, seeding, running tests, and screenshots).
  - **Public Demo:** Deploy a live public demo instance with pre-seeded 30+ employee dataset and verify `/health` and end-to-end UI workflows.
  - **Video Walkthrough:** Record a concise walkthrough demonstrating master data setup, company-wide roster generation, pod filtering, conflict detection, manual editing + revalidation, and draft-to-published approval.
  - **Assessment Submission:** Final review of repository cleanliness, commit history, live demo link, and submission package for DataStraw.
- **Dependencies:** Phase 5.
- **Testing Checkpoint 6:**
  - Clean clone + fresh DB setup reproduces the application and passes `pytest` end-to-end; public demo URL is live and verified.

---

## 2. Phase Dependency Graph

```text
Phase 1 (DB & Models)
   ├──> Phase 2 (CRUD Services & Master Data UI) ──┐
   └──> Phase 3 (Scheduling & Validation Engines) ───┼──> Phase 4 (Roster Service & Interactive UI) ──> Phase 5 (QA & Polish) ──> Phase 6 (Deploy, Docs, Demo & Submit)
```

---

## 3. Deployment Plan (Local / Assessment & Public Demo)
- **Database:** PostgreSQL 15+ instance (local or containerized via Docker Compose).
- **Application Server:** Uvicorn (`uvicorn smartroster.main:app --host 0.0.0.0 --port 8000`) with environment configuration via `.env` (`DATABASE_URL`, `APP_TIMEZONE`, `DEFAULT_HOLIDAY_POLICY`).
- **Migrations:** Run `alembic upgrade head` prior to application startup.
- **Verification:** Run `pytest` before deployment and verify `/health` endpoint returns HTTP 200 with DB connectivity check.
