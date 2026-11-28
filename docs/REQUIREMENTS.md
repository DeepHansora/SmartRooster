# SmartRoster — Requirements Specification

## 1. Project Overview
SmartRoster is a browser-based employee roster management system designed for an operations company managing multiple brands, processes, employees, and operational pods. It enables operations managers to configure brand-process operating calendars, manage employee availability and skills, deterministically generate company-wide monthly rosters, manually adjust assignments, validate constraints and coverage, and publish approved rosters.

---

## 2. Functional Requirements

### 2.1 Organization, Brands, Processes & Pods
- **FR-1.1 Operational Pods:** Create, view, update, and deactivate operational pods (e.g., Pod Alpha, Pod Beta) used to group brands and employees for organizational reporting and filtered roster views.
- **FR-1.2 Brand Management:** Create, view, update, and deactivate brands, specifying their operational pod and resource model (`SINGLE_RESOURCE` or `MULTI_RESOURCE`).
- **FR-1.3 Process Management:** Maintain a catalog of operational processes (e.g., Inbound Support, Outbound Sales, Quality Assurance, Escalations) and associate them with brands as **Brand Processes**.
- **FR-1.4 Brand-Process Coverage Configuration:** Configure minimum required headcount (`min_staff_required`), optional target headcount (`target_staff`), and optional maximum headcount (`max_staff_allowed`) per brand-process.

### 2.2 Calendars & Public Holidays
- **FR-2.1 Brand-Process Operating Days:** Configure operating days of the week (Monday–Sunday) independently for each brand-process, including day-specific `min_staff_override` and `max_staff_override` values.
- **FR-2.2 Public Holidays:** Maintain a central list of public holidays (date, name, description).
- **FR-2.3 Hierarchical Brand & Process Holiday Rules:** Configure public holiday policies (`CLOSED`, `OPEN_NORMAL`, `OPEN_REDUCED`) at the brand level (default) and optionally override them at the brand-process level, with a defined system fallback (`CLOSED`) when no explicit policy exists.

### 2.3 Employee Profiles, Skills & Availability
- **FR-3.1 Employee Directory:** Support at least 30 active employees (scalable to hundreds) with name, employee code, email, designation, primary pod, cross-brand scheduling permission (`allow_cross_brand_same_day`), consecutive work-day limit, and active status.
- **FR-3.2 Multi-Brand & Multi-Process Mapping:** Assign employees to one or more brand-processes across one or more brands, including whether an assignment is primary or secondary.
- **FR-3.3 Weekly Offs:** Configure one or more mandatory weekly off days per employee (e.g., Saturday and Sunday, or a single rotating weekday) with `effective_from` and optional `effective_to` dates to support schedule changes over time.
- **FR-3.4 Planned Leaves & Comp-Offs:** Record, approve, reject, and cancel employee leave requests (`PLANNED_LEAVE`, `COMP_OFF`, `SICK_LEAVE`).
- **FR-3.5 Employee Preferences:** Record soft scheduling preferences (e.g., preferred weekly off day, preferred brand, max consecutive working days preference) separately from mandatory rules.

### 2.4 Monthly Roster Generation
- **FR-4.1 Company-Wide Monthly Roster Generation:** Generate a **company-wide** monthly roster (`YYYY-MM`) in `DRAFT` status using deterministic Python scheduling logic. Generating at the company level prevents cross-pod double booking when employees work across pods/brands.
- **FR-4.2 Pod-Wise Filtered Views:** Provide pod-wise schedule views as filtered projections of the company-wide roster (filtered by brand pod or employee pod).
- **FR-4.3 Prior-Month History Continuity:** Account for trailing consecutive working days from the previous month's roster when generating and validating a new monthly roster.
- **FR-4.4 Transparent Infeasibility Reporting:** Never silently generate an invalid roster; if mandatory constraints or coverage targets cannot be satisfied, record explicit conflict/gap items on the draft roster and surface them to the manager.

### 2.5 Validation, Conflict Detection & Manual Editing
- **FR-5.1 Independent Validation:** Validate any roster (generated or manually edited) against all mandatory constraints and coverage requirements.
- **FR-5.2 Conflict & Coverage Gap Reporting:** Detect and persist conflicts and coverage gaps with exact `date`, `brand` (for brand/coverage conflicts; nullable for purely employee-level conflicts), `process` (where applicable), `employee` (where applicable), `conflict_type`, `severity`, and human-readable `reason`.
- **FR-5.3 Manual Roster Editing:** Allow managers to add, remove, or reassign employee shifts on a `DRAFT` roster via the web UI.
- **FR-5.4 Automatic Revalidation:** Automatically revalidate the roster immediately after any manual edit and update its conflict/coverage status.

### 2.6 Draft & Published Roster Lifecycle
- **FR-6.1 Draft & Published States:** Support `DRAFT`, `PUBLISHED`, and `ARCHIVED` roster states.
- **FR-6.2 Non-Destructive Editing of Published Rosters:** Retain the original `PUBLISHED` roster state untouched while changes are prepared in a new `DRAFT` version; only transition the new version to `PUBLISHED` (and archive the prior version) when a manager explicitly approves/publishes it.
- **FR-6.3 Publish Gate:** Prevent publishing a roster that contains blocking (`ERROR`) validation conflicts.

### 2.7 Web UI & Reporting
- **FR-7.1 Calendar / Matrix Roster View:** Display monthly rosters in a Bootstrap 5 tabular/calendar view filterable by pod, brand, process, and employee, with clear visual indicators for leaves, holidays, weekly offs, and conflicts.
- **FR-7.2 Conflict & Coverage Dashboard:** Display a summary of coverage gaps, conflicts, and per-employee workload (working days, weekly offs, leaves).

---

## 3. Non-Functional Requirements
- **NFR-1 Determinism:** Given identical database state and inputs, the scheduling engine must produce the exact same monthly roster every time (no unseeded randomness).
- **NFR-2 Performance:** Monthly roster generation and full validation for 30–100 employees across 10+ brand-processes must complete within 3 seconds.
- **NFR-3 Layered Maintainability:** Strict separation of concerns across FastAPI routers, service layer, domain/scheduling engine, SQLAlchemy 2.0 models, Pydantic schemas, and Jinja2 templates.
- **NFR-4 Data Integrity:** Enforce referential integrity, unique constraints, and check constraints at the PostgreSQL level; manage all schema evolution via Alembic migrations.
- **NFR-5 Auditability:** Track creation timestamps, `AUTO` vs `MANUAL` assignment sources, roster version lineage (`parent_roster_id`), and publish metadata (`published_by`, `published_at`).
- **NFR-6 Simplicity & Stack Compliance:** Built solely with Python 3.12+, FastAPI, Jinja2, HTML/CSS/JS, Bootstrap 5, PostgreSQL, SQLAlchemy 2.0, Alembic, Pydantic, and Pytest (no React, Redis, Celery, or microservices).

---

## 4. Business Rules
1. **Separate Calendars:** Brand-process operating calendars and employee availability are independent entities. A brand may operate 7 days a week while an employee only works 5 days a week.
2. **Leave Precedence:** An `APPROVED` planned leave, sick leave, or comp-off on date $D$ strictly overrides normal employee availability and weekly schedules.
3. **Hierarchical Public Holiday Policy & Fallback:**
   - A public holiday does not automatically close all brands or processes.
   - Policy resolution order for `(brand_process, holiday)`:
     1. **Brand-Process Override** (`brand_process_holiday_policies`) if defined.
     2. **Brand Default** (`brand_holiday_policies`) if defined.
     3. **System Fallback** (`DEFAULT_HOLIDAY_POLICY`, defaulting to `CLOSED`) if neither is configured.
4. **Multi-Process & Cross-Brand Scheduling:**
   - One employee may be qualified for and assigned to multiple processes within the **same** brand on the same day when `allow_multi_process_same_employee` is enabled.
   - One employee may be qualified for multiple **different** brands, but **cannot** work for two different brands on the same date by default (`allow_cross_brand_same_day = False`). Cross-brand scheduling on the same date is only allowed if explicitly enabled for that employee (`allow_cross_brand_same_day = True`).
5. **Single-Resource vs. Multi-Resource Brands:**
   - Single-resource brands (`SINGLE_RESOURCE`) require at most 1 distinct assigned employee per operating day (who may handle one or more of the brand's processes).
   - Multi-resource brands (`MULTI_RESOURCE`) require multiple concurrent employees across one or more processes according to each brand-process's `min_staff_required` (and optional `target_staff`).
6. **Company-Wide Generation & Pod Views:** Rosters are generated company-wide so cross-pod/cross-brand conflicts are prevented globally; pod-wise schedules are filtered views of the company-wide roster.
7. **Manager Approval Gate:** Published rosters are immutable. Any post-publish modification creates a new `DRAFT` version referencing the published roster until a manager approves and publishes it.
8. **Constrained-First Scheduling & Fairness:** The scheduler fills the most constrained slots first (fewest eligible available candidates), breaking ties by process priority, workload fairness, and deterministic employee IDs, while avoiding consuming scarce multi-skilled employees on less constrained slots.

---

## 5. Assumptions
- **A-1 Daily Shift Granularity (Phase 1 Baseline):** Initial roster scheduling operates at **daily** granularity (1 primary shift/day per brand-process).
- **A-2 Manager Role & Authentication Scope:** A lightweight manager/user model or session-based manager identity is sufficient for tracking `approved_by` / `published_by`; full enterprise SSO/RBAC is out of scope for the initial assessment unless requested.
- **A-3 Leave Approval Workflow:** Leaves are created and approved/rejected by managers in the system before or during roster planning; pending leaves do not block scheduling until approved (they raise a `WARNING` during validation).
- **A-4 Single Timezone:** All dates and operating calendars operate in a single configured company timezone (e.g., `Asia/Kolkata` or `UTC` configurable via environment settings).
- **A-5 Monthly Horizon & First-Month Baseline:** Rosters are generated and published per calendar month (`year`, `month`). When no previous month's roster exists (e.g., initial month of operation), prior consecutive working days default to `0`.

---

## 6. Mandatory Constraints vs. Soft Preferences

### Mandatory Constraints (Hard — `ERROR` severity, blocks publishing)
1. **Qualification:** An employee can only be assigned to a `brand_process` they are actively mapped to in `employee_brand_processes`.
2. **Operating Calendar & Holiday Policy:** Assignments can only be made on dates when the `brand_process` is operating (respecting weekday schedule and resolved holiday policy).
3. **Approved Leave Override:** An employee with an `APPROVED` leave/comp-off on date $D$ cannot be scheduled on date $D$.
4. **Weekly Off:** An employee cannot be scheduled on any of their active mandatory weekly off days for date $D$.
5. **Cross-Brand Double Booking:** An employee cannot be assigned to two different brands on the same date unless `allow_cross_brand_same_day = True` on that employee.
6. **Multi-Process Same Brand:** An employee cannot be assigned to multiple processes of the same brand on the same date unless `allow_multi_process_same_employee = True`.
7. **Minimum Coverage:** Each operating `brand_process` on date $D$ must have at least `effective_min_staff` assigned employees.
8. **Maximum Coverage & Single-Resource Limit:** Assigned employees for a `brand_process` on date $D$ must not exceed `effective_max_staff` (if configured), and `SINGLE_RESOURCE` brands must not exceed 1 distinct employee per day.
9. **Max Consecutive Work Days (Hard Cap):** An employee cannot exceed `max_consecutive_work_days` (including trailing consecutive days carried over from the previous month's roster).

### Soft Constraints / Preferences (`WARNING` severity, does not block publishing)
1. **Preferred Weekly Off:** Respecting an employee's preferred off day when weekly offs are flexible.
2. **Preferred Brand:** Assigning an employee to their primary/preferred brand when multiple qualified brands need coverage.
3. **Target Staffing (`target_staff`):** Flagging if an operating brand-process meets `min_staff_required` but falls below `target_staff` (optional informational/warning signal).
4. **Workload Balance:** Keeping monthly working days balanced across employees in the same pod/skill pool.
5. **Pending Leave Notice:** Flagging assignments on dates where the employee has a `PENDING` leave request.

---

## 7. Optional / Future Features (Post-MVP)
- **OF-1** Multi-shift support per day (Morning / Evening / Night) with shift-turnaround rest rules.
- **OF-2** Automated comp-off balance accrual when an employee works on a public holiday or weekly off.
- **OF-3** CSV / Excel / PDF roster export for payroll and external sharing.
- **OF-4** Employee self-service portal for viewing rosters and submitting leave requests.
- **OF-5** Side-by-side diff view comparing a `DRAFT` roster against its parent `PUBLISHED` roster.
