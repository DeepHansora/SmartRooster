# SmartRoster — System Architecture

## 1. Architectural Style & Technology Stack
SmartRoster follows a **modular layered monolith** architecture built with:
- **Web & API Layer:** FastAPI + Jinja2 + HTML/CSS/JavaScript + Bootstrap 5
- **Business Logic & Domain Layer:** Pure Python 3.12+ services, deterministic `SchedulingEngine`, and independent `ValidationEngine`
- **Data Access & Persistence Layer:** SQLAlchemy 2.0 (declarative models & repositories/DAOs) + PostgreSQL + Alembic
- **Validation & Serialization:** Pydantic v2
- **Testing:** Pytest

No React, Redis, Celery, or microservices are used.

---

## 2. Proposed Directory Structure

```text
SmartRoster/
├── alembic/                    # Alembic migration scripts & env.py
├── alembic.ini
├── docs/                       # Phase 0 architecture & planning docs
├── src/
│   └── smartroster/
│       ├── main.py             # FastAPI app factory & lifespan
│       ├── config.py           # Pydantic BaseSettings (DB URL, timezone, holiday fallback)
│       ├── database.py         # SQLAlchemy 2.0 engine & SessionLocal
│       ├── models/             # SQLAlchemy 2.0 ORM models
│       ├── schemas/            # Pydantic v2 request/response/domain DTOs
│       ├── repositories/       # Database access & query encapsulation
│       ├── services/           # Application orchestration services
│       ├── engine/             # Pure Python scheduling & validation engines
│       │   ├── scheduler.py    # Deterministic monthly roster generator
│       │   ├── validator.py    # Independent roster validation engine
│       │   └── types.py        # Pure dataclasses/structs for engine I/O
│       ├── routers/            # FastAPI routers (HTML UI + JSON API endpoints)
│       ├── templates/          # Jinja2 HTML templates (Bootstrap 5)
│       └── static/             # CSS & vanilla JS for interactive roster grid
└── tests/
    ├── unit/                   # Pure engine & validator unit tests
    ├── integration/            # Repository & service tests with PostgreSQL
    └── api/                    # FastAPI TestClient route tests
```

---

## 3. Layer Responsibilities

1. **Routers (`routers/`):**
   - Handle HTTP requests, form submissions, and query parameters (including pod/brand/process/employee filter parameters on roster views).
   - Validate input payloads via Pydantic schemas.
   - Delegate all business logic to `services/` and render Jinja2 templates or return JSON responses.
   - Contain **zero** SQL queries and **zero** scheduling/validation logic.

2. **Services (`services/`):**
   - Orchestrate transactions, load domain data via repositories, invoke `engine/scheduler.py` or `engine/validator.py`, and persist results.
   - Key services: `OrganizationService`, `CalendarService`, `EmployeeService`, `LeaveService`, `RosterService`.
   - Enforce lifecycle rules (e.g., creating a new `DRAFT` version when editing a `PUBLISHED` roster; blocking publish when `has_blocking_conflicts` is `True`; loading prior month's trailing work history).

3. **Engine (`engine/`):**
   - **Completely decoupled** from FastAPI, HTTP, and SQLAlchemy ORM sessions.
   - Accepts immutable/plain Python data structures (`SchedulingInput`, `RosterSnapshot`) and returns deterministic outputs (`SchedulingResult`, `ValidationResult`).
   - Easily unit-testable in milliseconds without a database.

4. **Repositories (`repositories/`):**
   - Encapsulate SQLAlchemy 2.0 `select()` / `insert()` / `update()` / `delete()` queries.
   - Provide clean data-loading methods (e.g., `get_roster_with_assignments()`, `get_trailing_assignments_for_month()`, `get_approved_leaves_for_month()`).

5. **Models (`models/`) & Schemas (`schemas/`):**
   - `models/`: SQLAlchemy 2.0 ORM definitions mapping 1-to-1 to PostgreSQL tables.
   - `schemas/`: Pydantic v2 models for API/form validation and service DTOs.

---

## 4. Request Flow

### 4.1 Generate Company-Wide Monthly Roster
1. Manager submits `POST /rosters/generate` with `(year, month)`.
2. `RosterRouter` validates input with `RosterGenerateRequest` and calls `RosterService.generate_monthly_roster()`.
3. `RosterService` loads:
   - Active pods, brands, brand-processes, operating days, public holidays, brand-level holiday policies, and brand-process holiday overrides.
   - Active employees (`allow_cross_brand_same_day`, `max_consecutive_work_days`), skills, weekly offs (with effective dates), preferences, and approved/pending leaves for the target month.
   - Trailing assignment history from the previous month's roster (up to the maximum `max_consecutive_work_days` window before day 1 of the target month).
4. `RosterService` passes these plain DTOs into `SchedulingEngine.generate()`.
5. `SchedulingEngine` deterministically produces candidate assignments for the entire company.
6. `RosterService` passes the candidate assignments and prior-month history to `ValidationEngine.validate()` (generation and validation remain separate steps).
7. `RosterService` persists the new `DRAFT` roster, `roster_assignments`, and `roster_conflicts` in a single database transaction.
8. Router redirects or renders the roster view (optionally filtered by `pod_id`, `brand_id`, `process_id`, or `employee_id`).

### 4.2 Manual Roster Edit & Revalidation
1. Manager edits an assignment on a `DRAFT` roster (or initiates edit on a `PUBLISHED` roster, which clones it into a new `DRAFT` version with `parent_roster_id` set).
2. `RosterService.update_assignment()` applies the change (`assignment_source = 'MANUAL'`).
3. `RosterService` immediately invokes `ValidationEngine.validate()` on the updated roster (including prior-month trailing work history).
4. Old `roster_conflicts` for that draft are replaced with the new validation results, updating `has_blocking_conflicts`.
5. UI refreshes the roster grid and conflict panel.

### 4.3 Manager Approval / Publish
1. Manager clicks **Publish** (`POST /rosters/{id}/publish`).
2. `RosterService.publish_roster()` runs a final `ValidationEngine.validate()` check.
3. If any `ERROR` conflicts exist, publishing is rejected with a clear list of blocking conflicts.
4. If valid, any prior `PUBLISHED` roster for the same `(year, month)` is transitioned to `ARCHIVED`, and the target draft is transitioned to `PUBLISHED` with `published_by` and `published_at` recorded.

---

## 5. Scheduling Engine Design (`engine/scheduler.py`)

The scheduling engine is **100% deterministic** and operates in clear stages:

1. **Calendar & Holiday Resolution:**
   - For every date $D$ in `(year, month)` and every active `brand_process`:
     - Read `brand_process_operating_days` for `D.weekday()`. If `is_operating == False`, required staff = 0.
     - Otherwise, determine baseline `min_staff` (`min_staff_override` or `min_staff_required`) and `max_staff` (`max_staff_override` or `max_staff_allowed`).
     - If $D$ is a `public_holidays` date, resolve policy in strict precedence order:
       1. `brand_process_holiday_policies` (process-level override)
       2. `brand_holiday_policies` (brand-level default)
       3. System fallback `DEFAULT_HOLIDAY_POLICY` (`CLOSED`)
     - Apply resolved policy:
       - `CLOSED` -> non-operating (min=0, max=0)
       - `OPEN_REDUCED` -> `min_staff = reduced_min_staff`, `max_staff = reduced_max_staff` (if set)
       - `OPEN_NORMAL` -> keep baseline weekday `min_staff` / `max_staff`.
2. **Employee Availability & History Initialization:**
   - Initialize each employee's consecutive working-day streak from the previous month's trailing roster history.
   - For every active employee and date $D$:
     - Mark `UNAVAILABLE` if $D$ falls within an `APPROVED` leave/comp-off.
     - Mark `UNAVAILABLE` if `D.weekday()` matches any active `employee_weekly_offs` row where `effective_from <= D` and (`effective_to IS NULL OR D <= effective_to`).
     - Otherwise `AVAILABLE`.
3. **Constrained-First Demand Ordering (Most Constrained Slot First):**
   - For each date $D$, compute the eligible & available candidate pool for every operating `brand_process`.
   - Sort `(date, brand_process)` demand slots by:
     1. `date` ascending
     2. **Constraint tightness / scarcity** (fewest eligible available candidates relative to `min_staff` — Most Constrained Variable first)
     3. `brand_process.priority` ascending (tie-breaker)
     4. `brand_process.id` ascending (final deterministic tie-breaker)
4. **Candidate Selection & Scarce-Resource Preservation:**
   - Filter employees who are qualified (`employee_brand_processes.is_active == True`), `AVAILABLE` on date $D$, within `max_consecutive_work_days`, and satisfy:
     - Cross-brand rule: not already assigned to a different brand on date $D$ (unless `employee.allow_cross_brand_same_day == True`).
     - Multi-process rule: not already assigned to another process on the same brand on date $D$ (unless `brand_process.allow_multi_process_same_employee == True`).
     - Single-resource rule: if `brand.resource_mode == 'SINGLE_RESOURCE'` and another employee is already assigned to that brand on date $D$, only that same employee is eligible (and only if `allow_multi_process_same_employee == True`).
   - Rank eligible candidates deterministically to **avoid consuming scarce resources on less constrained slots**:
     1. **Lowest remaining-slot contention on date $D$** (prefer employees who are eligible for *fewer* remaining unfilled slots on date $D$, preserving versatile/scarce employees for tighter slots)
     2. **Workload fairness** (lowest total assigned days so far in the month)
     3. **Skill & soft preference match** (`is_primary`, `skill_rank`, `preferred_brand_id`)
     4. `employee.id` ascending (final deterministic tie-breaker)
5. **Minimum Coverage First, Optional Target Staffing Second:**
   - First pass guarantees `effective_min_staff` is filled where feasible.
   - Optional second pass (if `target_staff` is configured and excess eligible capacity remains) tops up slots toward `target_staff` without exceeding `effective_max_staff` or violating any hard constraint.
6. **Explicit Gap Handling:**
   - If fewer than `effective_min_staff` eligible employees exist for a slot, assign as many valid employees as possible and **never** violate hard constraints to fill a slot. The subsequent `ValidationEngine` pass records an `UNDER_COVERAGE` (`ERROR`) conflict with exact date, brand, process, and reason.

---

## 6. Validation Engine Design (`engine/validator.py`)

The `ValidationEngine` is completely independent of how a roster was created (auto-generated or manually edited). Given a `RosterSnapshot` (plus prior-month trailing work dates) and configuration rules, it executes modular rule checks and emits `ConflictItem` records:

1. **Qualification Check:** Every assignment's employee must have an active mapping in `employee_brand_processes`. -> `UNQUALIFIED_EMPLOYEE` (`ERROR`, `brand_id` populated)
2. **Operating Calendar & Holiday Check:** Assignments on non-operating weekdays or `CLOSED` resolved holidays. -> `HOLIDAY_CONFLICT` / `NON_OPERATING_DAY` (`ERROR`, `brand_id` populated)
3. **Leave Override Check:** Assignments on dates with `APPROVED` leave/comp-off. -> `LEAVE_CONFLICT` (`ERROR`, `brand_id = NULL`, `employee_id` populated)
4. **Weekly Off Check:** Assignments on an employee's active mandatory weekly off. -> `WEEKLY_OFF_CONFLICT` (`ERROR`, `brand_id = NULL`, `employee_id` populated)
5. **Cross-Brand, Multi-Process & Single-Resource Checks:**
   - Same employee assigned to $> 1$ distinct brand on the same date when `allow_cross_brand_same_day == False`. -> `CROSS_BRAND_DOUBLE_BOOKING` (`ERROR`, `brand_id = NULL`, `employee_id` populated)
   - `SINGLE_RESOURCE` brand having $> 1$ distinct employee on the same date. -> `SINGLE_RESOURCE_VIOLATION` (`ERROR`, `brand_id` populated)
   - Same employee assigned to $> 1$ process in the same brand when `allow_multi_process_same_employee == False`. -> `MULTI_PROCESS_VIOLATION` (`ERROR`, `brand_id` populated)
6. **Consecutive Work Days Check:** Employee working $> \text{max\_consecutive\_work\_days}$ in a row (including prior-month trailing streak). -> `MAX_CONSECUTIVE_DAYS` (`ERROR`, `brand_id = NULL`, `employee_id` populated)
7. **Coverage Check (Per Operating Brand-Process & Date):**
   - Assigned count `< effective_min_staff` -> `UNDER_COVERAGE` (`ERROR`, `brand_id` & `brand_process_id` populated)
   - Assigned count `> effective_max_staff` (if set) -> `OVER_COVERAGE` (`ERROR`, `brand_id` & `brand_process_id` populated)
   - Assigned count `>= effective_min_staff` but `< target_staff` (if set) -> `BELOW_TARGET_STAFF` (`WARNING`, `brand_id` & `brand_process_id` populated)
8. **Soft Preference & Pending Leave Checks:**
   - Pending leave on assigned date -> `PENDING_LEAVE_NOTICE` (`WARNING`, `brand_id = NULL`, `employee_id` populated)
   - Preference mismatch -> `SOFT_PREFERENCE_MISMATCH` (`WARNING`, `brand_id = NULL`, `employee_id` populated)

Every conflict item carries `conflict_date`, `brand_id` (populated for coverage/brand/process conflicts, `NULL` for employee-level conflicts), `brand_process_id` (where applicable), `employee_id` (where applicable), `conflict_type`, `severity`, and a clear `reason` string.
