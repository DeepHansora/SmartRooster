# SmartRoster — Intelligent Workforce Scheduling and Roster Management System

**Repository:** https://github.com/DeepHansora/SmartRooster  
**Live Application:** https://smartrooster.onrender.com  
> *Note: The live demo is hosted on Render's free tier and may sleep after periods of inactivity; the first request can take ~30–50 seconds to wake up.*

---

## 1. Project Overview
SmartRoster is a browser-based workforce scheduling and monthly roster management system built for operations teams managing multiple brands, operational processes, operational pods, and multi-skilled employees. It provides a deterministic Python scheduling engine, an independent validation engine, a constraint-preserving draft auto-repair workflow, manual roster editing with instant revalidation, and a versioned draft-to-published approval lifecycle.

---

## 2. Problem Statement
Operations companies running multi-brand contact centers and back-office pods face complex monthly rostering challenges:
- **Decoupled Calendars:** Each brand-process has its own operating days and public holiday rules (`CLOSED`, `OPEN_NORMAL`, `OPEN_REDUCED`), which are independent of employee availability.
- **Multi-Brand & Multi-Process Staffing:** Employees may hold skills across multiple processes and brands, subject to `SINGLE_RESOURCE` exclusivity (at most 1 distinct employee per brand/day), `MULTI_RESOURCE` staffing minimums, and configurable cross-brand same-day permissions.
- **Hard Rules vs. Soft Preferences:** Approved leaves, effective-dated mandatory weekly offs, and consecutive working-day limits (including prior-month carryover) must never be violated, while soft employee preferences and target staffing should be honored when feasible.
- **Safe Editing & Immutability:** Managers need to inspect conflicts, make manual adjustments, and approve rosters without mutating previously published schedules.

---

## 3. Key Features
- **Organization & Staffing Configuration:** Manage operational pods, `SINGLE_RESOURCE` and `MULTI_RESOURCE` brands, processes, and brand-process staffing bounds (`min_staff_required`, `target_staff`, `max_staff_allowed`, `priority`, `allow_multi_process_same_employee`).
- **Hierarchical Calendar & Holiday Policies:** Configure per-brand-process operating days (Mon–Sun with day-level min/max overrides) and resolve public holiday rules using strict precedence: **Process Override > Brand Default > `CLOSED` Fallback**.
- **Employee Directory, Skills & Availability:** Manage 30+ employees, multi-brand/multi-process skill rankings, effective-dated mandatory weekly offs, soft preferences, and leave workflows (`PENDING` → `APPROVED` / `REJECTED` / `CANCELLED`).
- **Deterministic Monthly Roster Generation:** Company-wide scheduling prevents cross-pod double booking, with pod/brand/process/employee filtered views.
- **Independent Validation & Conflict Tracking:** Validates all mandatory (`ERROR`) and soft (`WARNING`) rules independently of the scheduler and persists structured `roster_conflicts`.
- **Safe Auto-Repair & Manual Editing:** Manually add, replace, or remove assignments on `DRAFT` rosters (or run constraint-preserving Auto-Repair) with atomic revalidation.
- **Draft-to-Published Lifecycle:** Enforces a publish gate blocking `ERROR` conflicts, atomically archives any prior `PUBLISHED` version for the same month, and keeps `PUBLISHED` and `ARCHIVED` rosters immutable.
- **Server-Side Pagination:** SQL `LIMIT`/`OFFSET` pagination across all master-data lists, roster lists, assignments, and conflicts (`10`, `20`, `50` page sizes) while preserving active filters and tab state.

---

## 4. Technology Stack
- **Language:** Python 3.12+ (tested on Python 3.13)
- **Web Framework & Templating:** FastAPI, Jinja2, HTML, CSS, JavaScript, Bootstrap 5
- **Database & ORM:** PostgreSQL, SQLAlchemy 2.0 (synchronous), Alembic
- **Validation & Settings:** Pydantic v2, `pydantic-settings`
- **Testing:** Pytest, HTTPX (`TestClient`)

---

## 5. System Architecture
SmartRoster is structured as a **modular layered monolith**:

- **Routers (`app/api/routes/`):**
  - Thin REST API routers (`/api/pods`, `/api/brands`, `/api/processes`, `/api/brand-processes`, `/api/calendar`, `/api/employees`, `/api/leaves`, `/api/rosters`, `/health`).
  - HTML UI router (`app/api/routes/ui.py`) using POST/Redirect/GET (`303 See Other`) and Jinja2 templates.
- **Services (`app/services/`):**
  - Transaction and business-rule orchestration (`OrganizationService`, `CalendarService`, `EmployeeService`, `LeaveService`, `RosterService`) with domain exceptions (`NotFoundError` → 404, `ConflictError` → 409, `BusinessRuleError` → 400).
- **Pure-Python Engines (`app/engine/`):**
  - `SchedulingEngine` (`app/engine/scheduler.py`) and `ValidationEngine` (`app/engine/validator.py`) operate on immutable dataclasses (`app/engine/types.py`) with zero FastAPI, SQLAlchemy, or PostgreSQL coupling.
- **Repositories (`app/repositories/`):**
  - Encapsulate SQLAlchemy 2.0 queries and server-side `COUNT(*)` + `LIMIT`/`OFFSET` pagination (`app/repositories/pagination.py`).
- **Models & Schemas (`app/models/`, `app/schemas/`):**
  - SQLAlchemy 2.0 ORM models and Pydantic v2 request/response DTOs.

---

## 6. Scheduling Engine
Implemented in [app/engine/scheduler.py](app/engine/scheduler.py) and [app/engine/validator.py](app/engine/validator.py):

- **Constraint-Based Allocation:** Orders daily demand slots **most-constrained first** (fewest eligible available candidates), breaking ties by `priority`, workload fairness (fewest days worked so far in the month), least contention across remaining slots, and `employee_id`.
- **Weekly Offs & Approved Leaves:** `APPROVED` leaves and active effective-dated weekly offs (`effective_from <= date, and (effective_to is NULL or date <= effective_to)`) are hard blocks; `PENDING` leaves emit `PENDING_LEAVE_NOTICE` (`WARNING`) only.
- **Maximum Consecutive Working Days:** Tracks daily streaks per employee initialized from the previous month's **`PUBLISHED`** roster (`prior_consecutive_work_days`, defaulting to `0` if none exists).
- **`SINGLE_RESOURCE` vs. `MULTI_RESOURCE` Brands:**
  - `SINGLE_RESOURCE`: Enforces at most **1 distinct employee** per brand per day (allowing that employee to cover multiple processes on the same brand only when `allow_multi_process_same_employee=True`).
  - `MULTI_RESOURCE`: Allows multiple distinct employees across processes up to configured staffing bounds.
- **Minimum & Target Staffing:** Pass 1 satisfies `min_staff_required` (emitting explicit `UNDER_COVERAGE` errors if infeasible); Pass 2 optionally tops up toward `target_staff` without exceeding `max_staff_allowed`.
- **Conflict Detection & Safe Auto-Repair:** `RosterService.repair_draft_roster()` (`POST /api/rosters/{id}/repair`) resolves avoidable `UNDER_COVERAGE` gaps via constraint-preserving direct fills and `SINGLE_RESOURCE` multi-process swaps, then revalidates the entire draft without ever weakening hard rules.

---

## 7. Roster Lifecycle
1. **Generate (`POST /api/rosters/generate` / `POST /rosters/generate`):** Creates a company-wide `DRAFT` roster (`version = 1`, or `version + 1` with `parent_roster_id` when `regenerate=true`).
2. **Validate:** `ValidationEngine.validate()` runs independently after generation and persists `ERROR` and `WARNING` rows in `roster_conflicts`.
3. **Repair (`POST /api/rosters/{id}/repair`):** Optionally resolves constraint-preserving `UNDER_COVERAGE` gaps on `DRAFT` rosters and revalidates.
4. **Manually Edit (`POST /api/rosters/{id}/assignments`, `PATCH / DELETE /api/rosters/{id}/assignments/{assignment_id}`):** Adds, replaces, or removes assignments on `DRAFT` rosters (`assignment_source="MANUAL"`) with atomic revalidation after every edit.
5. **Publish (`POST /api/rosters/{id}/publish`):** Locks the draft (`FOR UPDATE`), revalidates the full roster, blocks with HTTP `409` if any `ERROR` exists (allowing `WARNING`-only rosters), archives any prior `PUBLISHED` roster for that month, and transitions the draft to `PUBLISHED`.
6. **Immutability:** `PUBLISHED` and `ARCHIVED` rosters are strictly read-only in both API (`409 Conflict`) and UI.

---

## 8. Database Design
SmartRoster uses **16 normalized PostgreSQL tables** managed via SQLAlchemy 2.0 and Alembic:
- **Organization:** `pods`, `brands`, `processes`, `brand_processes`
- **Calendar & Holidays:** `brand_process_operating_days`, `public_holidays`, `brand_holiday_policies`, `brand_process_holiday_policies`
- **Employees & Availability:** `employees`, `employee_brand_processes`, `employee_weekly_offs`, `employee_preferences`, `leave_requests`
- **Rosters:** `rosters` (company-wide with partial unique index `uq_one_published_roster_per_period` on `(year, month) WHERE status = 'PUBLISHED'`), `roster_assignments`, `roster_conflicts` (nullable `brand_id` for employee-level conflicts).

---

## 9. Project Structure

```text
SmartRooster/
├── alembic.ini
├── requirements.txt
├── .env.example
├── docs/                           # Phase 0 architecture, requirements, DB & plan docs
├── migrations/
│   ├── env.py
│   ├── script.py.mako
│   └── versions/
│       └── afa394e979a7_initial_schema.py
├── app/
│   ├── main.py                     # FastAPI app, exception handlers, static mount
│   ├── core/config.py              # Pydantic Settings + Render DATABASE_URL normalization
│   ├── db/
│   │   ├── base.py                 # SQLAlchemy 2.0 DeclarativeBase
│   │   ├── session.py              # Sync engine, SessionLocal, get_db
│   │   └── seed.py                 # Idempotent master-data seed script (32 employees)
│   ├── models/                     # organization.py, calendar.py, employee.py, roster.py
│   ├── schemas/                    # Pydantic v2 schemas + pagination.py
│   ├── repositories/               # SQLAlchemy queries + pagination.py
│   ├── services/                   # Business logic, exceptions, repair & publishing
│   ├── engine/                     # Pure Python types.py, scheduler.py, validator.py
│   ├── api/routes/                 # REST API routers + ui.py + health.py
│   ├── templates/                  # Bootstrap 5 + Jinja2 templates & partials
│   └── static/                     # css/app.css and js/app.js
└── tests/                          # 69 unit, integration, API, UI, pagination & E2E tests
```

---

## 10. Local Installation and Setup (Windows PowerShell)

```powershell
# 1. Clone the repository
git clone https://github.com/DeepHansora/SmartRooster.git
cd SmartRooster

# 2. Create and activate a Python virtual environment
python -m venv SmartR
.\SmartR\Scripts\Activate.ps1

# 3. Install dependencies
pip install -r requirements.txt
```

---

## 11. Environment Configuration

Create a `.env` file from `.env.example` and configure your local PostgreSQL connection string:

```powershell
Copy-Item .env.example .env
```

`.env.example`:
```env
APP_NAME=SmartRoster
APP_ENV=development
DATABASE_URL=postgresql+psycopg://postgres:your_password@localhost:5432/smartroster
```

> `app/core/config.py` automatically normalizes `postgres://` and `postgresql://` URLs to `postgresql+psycopg://` for SQLAlchemy 2.0 + `psycopg[binary]`.

---

## 12. Database Migrations and Seeding

Ensure your PostgreSQL database (`smartroster`) exists, then run migrations and the idempotent seed script:

```powershell
# Apply Alembic migrations
alembic upgrade head

# Populate sample master data (3 pods, 10 brands, 5 processes, 32 employees, holidays, leaves)
python -m app.db.seed
```

---

## 13. Running the Application

```powershell
uvicorn app.main:app --reload
```

- **Web UI:** `http://127.0.0.1:8000/`
- **Roster Management:** `http://127.0.0.1:8000/rosters`
- **Swagger API Docs:** `http://127.0.0.1:8000/docs`
- **Health Check:** `http://127.0.0.1:8000/health`

---

## 14. Running Automated Tests

All database integration, API, UI, pagination, publishing, repair, and end-to-end tests run inside rolled-back PostgreSQL transactions (`SAVEPOINT`) so development data is never altered or truncated:

```powershell
python -m pytest -v
```

Current suite: **69 passing tests** across pure engine unit tests, PostgreSQL constraint checks, service/API/UI tests, pagination, publishing, auto-repair, and end-to-end lifecycle flows.

---

## 15. Deployment on Render
- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- **Health Check Path:** `/health`
- **Environment Variables:** `DATABASE_URL` (Render PostgreSQL connection string) and `APP_ENV=production`
- **One-Time Seeding (Render Free Tier without Shell):** Temporarily set the Start Command to `alembic upgrade head && python -m app.db.seed && uvicorn app.main:app --host 0.0.0.0 --port $PORT` for a single deploy, then restore the normal Start Command.

---

## 16. Future Improvements
- Multi-shift intraday scheduling (Morning / Evening / Night) with shift-turnaround rest rules.
- Multi-process lookahead inside `SchedulingEngine._select_best_candidate` to avoid `SINGLE_RESOURCE` partial-skill lockups during initial generation.
- Automated comp-off credit accrual when employees work on public holidays or weekly offs.
- CSV / Excel / PDF roster export and side-by-side version diffing.
- Role-based manager authentication and employee self-service leave submission.
