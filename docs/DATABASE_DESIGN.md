# SmartRoster — Database Design

## 1. Design Principles
- **Relational Integrity:** PostgreSQL with SQLAlchemy 2.0 ORM and Alembic migrations.
- **Normalized Core:** Brands, processes, operating calendars, holiday overrides, employees, availability/leaves, and rosters are modeled in separate normalized tables with explicit foreign keys.
- **Separation of Concerns:** Brand-process operating schedules and holiday rules are completely decoupled from employee availability and leave records.
- **Company-Wide Roster Integrity:** Monthly rosters are stored company-wide (no `pod_id` partition on `rosters`) so cross-pod/cross-brand constraints are enforced globally. Pod-wise schedules are filtered views.
- **Non-Destructive Versioning:** Published rosters remain immutable; edits occur on a `DRAFT` roster version linked via `parent_roster_id`.

---

## 2. Single-Resource vs. Multi-Resource Brand Representation
SmartRoster represents single-resource and multi-resource brands using **both** an explicit brand-level classification and structural process/coverage configuration:

1. **Brand Level (`brands.resource_mode`):**
   - `SINGLE_RESOURCE`: Indicates the brand is operated by a single dedicated resource per operating day.
   - `MULTI_RESOURCE`: Indicates the brand requires multiple concurrent resources across one or more processes.
2. **Process & Coverage Level (`brand_processes`):**
   - A **single-resource brand** typically has 1 `brand_process` with `min_staff_required = 1` and `max_staff_allowed = 1` (or multiple processes where `brands.resource_mode = 'SINGLE_RESOURCE'` enforces that at most **1 distinct employee** is assigned to the brand on any given date, handling one or more of its processes when `allow_multi_process_same_employee = True`).
   - A **multi-resource brand** has 1 or more `brand_processes` (e.g., *Inbound Support*, *Quality Audit*, *Escalations*) where the sum of `min_staff_required` across active processes on a day is $\ge 2$ (or a single process has `min_staff_required >= 2`).

---

## 3. Entity-Relationship Overview

```text
pods 1──* brands 1──* brand_processes *──1 processes
  │           │             │
  │           │             ├──* brand_process_operating_days
  │           │             ├──* brand_process_holiday_policies *──1 public_holidays
  │           │             ├──* employee_brand_processes *──1 employees
  │           │             └──* roster_assignments *──1 rosters
  │           │                                             │
  │           └──* brand_holiday_policies *──1 public_holidays
  │                                                         │
  └─────────────────────────* employees                     └──* roster_conflicts
                                │
                                ├──* employee_weekly_offs
                                ├──* employee_preferences
                                └──* leave_requests
```

---

## 4. Proposed Tables

### 4.1 `pods`
Logical operational groupings of brands and employees.
| Column | Type | Constraints / Notes |
|---|---|---|
| `id` | `INTEGER` | PK, autoincrement |
| `name` | `VARCHAR(100)` | NOT NULL, UNIQUE |
| `code` | `VARCHAR(30)` | NOT NULL, UNIQUE |
| `description` | `TEXT` | NULL |
| `is_active` | `BOOLEAN` | NOT NULL, DEFAULT `TRUE` |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` |

### 4.2 `brands`
Client brands managed by the operations company.
| Column | Type | Constraints / Notes |
|---|---|---|
| `id` | `INTEGER` | PK, autoincrement |
| `pod_id` | `INTEGER` | FK -> `pods.id` (ON DELETE RESTRICT), NOT NULL |
| `name` | `VARCHAR(120)` | NOT NULL, UNIQUE |
| `code` | `VARCHAR(30)` | NOT NULL, UNIQUE |
| `resource_mode` | `VARCHAR(20)` | NOT NULL, CHECK IN (`SINGLE_RESOURCE`, `MULTI_RESOURCE`) |
| `is_active` | `BOOLEAN` | NOT NULL, DEFAULT `TRUE` |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` |

### 4.3 `processes`
Catalog of operational processes (reusable across brands).
| Column | Type | Constraints / Notes |
|---|---|---|
| `id` | `INTEGER` | PK, autoincrement |
| `name` | `VARCHAR(120)` | NOT NULL, UNIQUE |
| `code` | `VARCHAR(30)` | NOT NULL, UNIQUE |
| `description` | `TEXT` | NULL |
| `is_active` | `BOOLEAN` | NOT NULL, DEFAULT `TRUE` |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` |

### 4.4 `brand_processes`
Junction & configuration table linking a brand to a process with coverage rules.
| Column | Type | Constraints / Notes |
|---|---|---|
| `id` | `INTEGER` | PK, autoincrement |
| `brand_id` | `INTEGER` | FK -> `brands.id` (ON DELETE CASCADE), NOT NULL |
| `process_id` | `INTEGER` | FK -> `processes.id` (ON DELETE RESTRICT), NOT NULL |
| `min_staff_required` | `INTEGER` | NOT NULL, CHECK `>= 0`, DEFAULT `1` |
| `target_staff` | `INTEGER` | NULL, CHECK `target_staff IS NULL OR target_staff >= min_staff_required` |
| `max_staff_allowed` | `INTEGER` | NULL, CHECK `max_staff_allowed IS NULL OR max_staff_allowed >= min_staff_required` |
| `allow_multi_process_same_employee` | `BOOLEAN` | NOT NULL, DEFAULT `FALSE` |
| `priority` | `INTEGER` | NOT NULL, DEFAULT `100` (lower = higher priority tie-breaker) |
| `is_active` | `BOOLEAN` | NOT NULL, DEFAULT `TRUE` |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` |

- **Unique Constraint:** `uq_brand_processes_brand_process` on `(brand_id, process_id)`
- **Check Constraint:** `ck_bp_target_le_max` ensuring `target_staff IS NULL OR max_staff_allowed IS NULL OR target_staff <= max_staff_allowed`

### 4.5 `brand_process_operating_days`
Defines which days of the week a brand-process operates and optional day-specific coverage overrides.
| Column | Type | Constraints / Notes |
|---|---|---|
| `id` | `INTEGER` | PK, autoincrement |
| `brand_process_id` | `INTEGER` | FK -> `brand_processes.id` (ON DELETE CASCADE), NOT NULL |
| `day_of_week` | `SMALLINT` | NOT NULL, CHECK `0 <= day_of_week <= 6` (0=Monday .. 6=Sunday) |
| `is_operating` | `BOOLEAN` | NOT NULL, DEFAULT `TRUE` |
| `min_staff_override` | `INTEGER` | NULL, CHECK `min_staff_override IS NULL OR min_staff_override >= 0` |
| `max_staff_override` | `INTEGER` | NULL, CHECK `max_staff_override IS NULL OR max_staff_override >= 0` |

- **Unique Constraint:** `uq_bp_operating_day` on `(brand_process_id, day_of_week)`
- **Check Constraint:** `ck_bp_op_day_min_le_max` ensuring `max_staff_override IS NULL OR min_staff_override IS NULL OR max_staff_override >= min_staff_override`

### 4.6 `public_holidays`
Master calendar of public holidays.
| Column | Type | Constraints / Notes |
|---|---|---|
| `id` | `INTEGER` | PK, autoincrement |
| `holiday_date` | `DATE` | NOT NULL |
| `name` | `VARCHAR(150)` | NOT NULL |
| `description` | `TEXT` | NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` |

- **Unique Constraint:** `uq_public_holidays_date_name` on `(holiday_date, name)`
- **Index:** `ix_public_holidays_date` on `(holiday_date)`

### 4.7 `brand_holiday_policies`
Brand-level default rules for public holidays.
| Column | Type | Constraints / Notes |
|---|---|---|
| `id` | `INTEGER` | PK, autoincrement |
| `brand_id` | `INTEGER` | FK -> `brands.id` (ON DELETE CASCADE), NOT NULL |
| `public_holiday_id` | `INTEGER` | FK -> `public_holidays.id` (ON DELETE CASCADE), NOT NULL |
| `policy_type` | `VARCHAR(20)` | NOT NULL, CHECK IN (`CLOSED`, `OPEN_NORMAL`, `OPEN_REDUCED`) |
| `reduced_min_staff` | `INTEGER` | NULL, CHECK `reduced_min_staff IS NULL OR reduced_min_staff >= 0` |
| `reduced_max_staff` | `INTEGER` | NULL, CHECK `reduced_max_staff IS NULL OR reduced_max_staff >= 0` |

- **Unique Constraint:** `uq_brand_holiday_policy` on `(brand_id, public_holiday_id)`
- **Check Constraint:** `ck_brand_holiday_reduced_bounds` ensuring `reduced_max_staff IS NULL OR reduced_min_staff IS NULL OR reduced_max_staff >= reduced_min_staff`

### 4.8 `brand_process_holiday_policies`
Brand-process-specific overrides for public holidays (takes precedence over `brand_holiday_policies`).
| Column | Type | Constraints / Notes |
|---|---|---|
| `id` | `INTEGER` | PK, autoincrement |
| `brand_process_id` | `INTEGER` | FK -> `brand_processes.id` (ON DELETE CASCADE), NOT NULL |
| `public_holiday_id` | `INTEGER` | FK -> `public_holidays.id` (ON DELETE CASCADE), NOT NULL |
| `policy_type` | `VARCHAR(20)` | NOT NULL, CHECK IN (`CLOSED`, `OPEN_NORMAL`, `OPEN_REDUCED`) |
| `reduced_min_staff` | `INTEGER` | NULL, CHECK `reduced_min_staff IS NULL OR reduced_min_staff >= 0` |
| `reduced_max_staff` | `INTEGER` | NULL, CHECK `reduced_max_staff IS NULL OR reduced_max_staff >= 0` |

- **Unique Constraint:** `uq_bp_holiday_policy` on `(brand_process_id, public_holiday_id)`
- **Check Constraint:** `ck_bp_holiday_reduced_bounds` ensuring `reduced_max_staff IS NULL OR reduced_min_staff IS NULL OR reduced_max_staff >= reduced_min_staff`

**Holiday Policy Resolution Precedence:**
1. `brand_process_holiday_policies` (if row exists for `(brand_process_id, public_holiday_id)`)
2. `brand_holiday_policies` (if row exists for `(brand_id, public_holiday_id)`)
3. System fallback policy (`DEFAULT_HOLIDAY_POLICY = 'CLOSED'`)

### 4.9 `employees`
Employee master table (supports 30+ and scales to hundreds).
| Column | Type | Constraints / Notes |
|---|---|---|
| `id` | `INTEGER` | PK, autoincrement |
| `employee_code` | `VARCHAR(30)` | NOT NULL, UNIQUE |
| `full_name` | `VARCHAR(150)` | NOT NULL |
| `email` | `VARCHAR(255)` | NOT NULL, UNIQUE |
| `pod_id` | `INTEGER` | FK -> `pods.id` (ON DELETE SET NULL), NULL |
| `designation` | `VARCHAR(100)` | NULL |
| `allow_cross_brand_same_day` | `BOOLEAN` | NOT NULL, DEFAULT `FALSE` |
| `max_consecutive_work_days` | `SMALLINT` | NOT NULL, DEFAULT `6`, CHECK `1 <= max_consecutive_work_days <= 14` |
| `is_active` | `BOOLEAN` | NOT NULL, DEFAULT `TRUE` |
| `joined_on` | `DATE` | NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` |

- **Index:** `ix_employees_pod_active` on `(pod_id, is_active)`

### 4.10 `employee_brand_processes`
Maps employees to the brand-processes they are qualified to work on (supports multi-brand and multi-process).
| Column | Type | Constraints / Notes |
|---|---|---|
| `id` | `INTEGER` | PK, autoincrement |
| `employee_id` | `INTEGER` | FK -> `employees.id` (ON DELETE CASCADE), NOT NULL |
| `brand_process_id` | `INTEGER` | FK -> `brand_processes.id` (ON DELETE CASCADE), NOT NULL |
| `is_primary` | `BOOLEAN` | NOT NULL, DEFAULT `FALSE` |
| `skill_rank` | `SMALLINT` | NOT NULL, DEFAULT `1` (1 = highest) |
| `is_active` | `BOOLEAN` | NOT NULL, DEFAULT `TRUE` |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` |

- **Unique Constraint:** `uq_emp_brand_process` on `(employee_id, brand_process_id)`
- **Index:** `ix_emp_bp_lookup` on `(brand_process_id, is_active)`

### 4.11 `employee_weekly_offs`
Mandatory weekly off days for each employee. Supports **multiple weekly off days** (e.g., Saturday and Sunday) and **effective-date changes** over time.
| Column | Type | Constraints / Notes |
|---|---|---|
| `id` | `INTEGER` | PK, autoincrement |
| `employee_id` | `INTEGER` | FK -> `employees.id` (ON DELETE CASCADE), NOT NULL |
| `day_of_week` | `SMALLINT` | NOT NULL, CHECK `0 <= day_of_week <= 6` |
| `effective_from` | `DATE` | NOT NULL, DEFAULT `'2000-01-01'` |
| `effective_to` | `DATE` | NULL, CHECK `effective_to IS NULL OR effective_to >= effective_from` |

- **Unique Constraint:** `uq_emp_weekly_off` on `(employee_id, day_of_week, effective_from)`
- **Index:** `ix_emp_weekly_off_lookup` on `(employee_id, effective_from, effective_to)`

### 4.12 `employee_preferences`
Soft scheduling preferences (never treated as mandatory blocks).
| Column | Type | Constraints / Notes |
|---|---|---|
| `id` | `INTEGER` | PK, autoincrement |
| `employee_id` | `INTEGER` | FK -> `employees.id` (ON DELETE CASCADE), NOT NULL, UNIQUE |
| `preferred_brand_id` | `INTEGER` | FK -> `brands.id` (ON DELETE SET NULL), NULL |
| `preferred_off_day` | `SMALLINT` | NULL, CHECK `0 <= preferred_off_day <= 6` |
| `max_work_days_per_week_pref` | `SMALLINT` | NULL, CHECK `1 <= max_work_days_per_week_pref <= 7` |
| `notes` | `TEXT` | NULL |

### 4.13 `leave_requests`
Planned leaves, comp-offs, and sick leaves. Approved entries override normal availability.
| Column | Type | Constraints / Notes |
|---|---|---|
| `id` | `INTEGER` | PK, autoincrement |
| `employee_id` | `INTEGER` | FK -> `employees.id` (ON DELETE CASCADE), NOT NULL |
| `leave_type` | `VARCHAR(20)` | NOT NULL, CHECK IN (`PLANNED_LEAVE`, `COMP_OFF`, `SICK_LEAVE`) |
| `start_date` | `DATE` | NOT NULL |
| `end_date` | `DATE` | NOT NULL, CHECK `end_date >= start_date` |
| `status` | `VARCHAR(20)` | NOT NULL, DEFAULT `PENDING`, CHECK IN (`PENDING`, `APPROVED`, `REJECTED`, `CANCELLED`) |
| `reason` | `TEXT` | NULL |
| `approved_by` | `VARCHAR(120)` | NULL |
| `approved_at` | `TIMESTAMPTZ` | NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` |

- **Index:** `ix_leave_requests_emp_dates_status` on `(employee_id, status, start_date, end_date)`

### 4.14 `rosters`
Company-wide monthly roster header supporting versioning, draft, and published states. Pod-wise schedules are filtered views of this company-wide roster.
| Column | Type | Constraints / Notes |
|---|---|---|
| `id` | `INTEGER` | PK, autoincrement |
| `year` | `SMALLINT` | NOT NULL, CHECK `year >= 2020` |
| `month` | `SMALLINT` | NOT NULL, CHECK `1 <= month <= 12` |
| `version` | `INTEGER` | NOT NULL, DEFAULT `1` |
| `status` | `VARCHAR(20)` | NOT NULL, DEFAULT `DRAFT`, CHECK IN (`DRAFT`, `PUBLISHED`, `ARCHIVED`) |
| `parent_roster_id` | `INTEGER` | FK -> `rosters.id` (ON DELETE SET NULL), NULL |
| `has_blocking_conflicts` | `BOOLEAN` | NOT NULL, DEFAULT `FALSE` |
| `generated_by` | `VARCHAR(120)` | NULL |
| `generated_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` |
| `published_by` | `VARCHAR(120)` | NULL |
| `published_at` | `TIMESTAMPTZ` | NULL |
| `notes` | `TEXT` | NULL |

- **Unique Constraint:** `uq_roster_period_version` on `(year, month, version)`
- **Partial Unique Index:** `uq_one_published_roster_per_period` on `(year, month) WHERE status = 'PUBLISHED'` — guarantees at most one active `PUBLISHED` company-wide roster per month.

### 4.15 `roster_assignments`
Individual daily employee assignments within a roster.
| Column | Type | Constraints / Notes |
|---|---|---|
| `id` | `INTEGER` | PK, autoincrement |
| `roster_id` | `INTEGER` | FK -> `rosters.id` (ON DELETE CASCADE), NOT NULL |
| `assignment_date` | `DATE` | NOT NULL |
| `employee_id` | `INTEGER` | FK -> `employees.id` (ON DELETE RESTRICT), NOT NULL |
| `brand_process_id` | `INTEGER` | FK -> `brand_processes.id` (ON DELETE RESTRICT), NOT NULL |
| `assignment_source` | `VARCHAR(20)` | NOT NULL, DEFAULT `AUTO`, CHECK IN (`AUTO`, `MANUAL`) |
| `notes` | `TEXT` | NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` |

- **Unique Constraint:** `uq_roster_assignment_emp_date_bp` on `(roster_id, employee_id, assignment_date, brand_process_id)`
- **Indexes:**
  - `ix_roster_assignments_roster_date` on `(roster_id, assignment_date)`
  - `ix_roster_assignments_roster_emp` on `(roster_id, employee_id, assignment_date)`
  - `ix_roster_assignments_roster_bp` on `(roster_id, brand_process_id, assignment_date)`

### 4.16 `roster_conflicts`
Persisted validation results (conflicts and coverage gaps) for a roster. `brand_id` is nullable for purely employee-level conflicts (e.g., leave conflict, weekly off conflict, cross-brand double booking, max consecutive days) and populated for brand/process coverage or configuration conflicts.
| Column | Type | Constraints / Notes |
|---|---|---|
| `id` | `INTEGER` | PK, autoincrement |
| `roster_id` | `INTEGER` | FK -> `rosters.id` (ON DELETE CASCADE), NOT NULL |
| `conflict_date` | `DATE` | NOT NULL |
| `brand_id` | `INTEGER` | FK -> `brands.id` (ON DELETE CASCADE), NULL |
| `brand_process_id` | `INTEGER` | FK -> `brand_processes.id` (ON DELETE CASCADE), NULL |
| `employee_id` | `INTEGER` | FK -> `employees.id` (ON DELETE SET NULL), NULL |
| `conflict_type` | `VARCHAR(40)` | NOT NULL (e.g., `UNDER_COVERAGE`, `OVER_COVERAGE`, `BELOW_TARGET_STAFF`, `LEAVE_CONFLICT`, `WEEKLY_OFF_CONFLICT`, `HOLIDAY_CONFLICT`, `NON_OPERATING_DAY`, `CROSS_BRAND_DOUBLE_BOOKING`, `SINGLE_RESOURCE_VIOLATION`, `MULTI_PROCESS_VIOLATION`, `UNQUALIFIED_EMPLOYEE`, `MAX_CONSECUTIVE_DAYS`, `PENDING_LEAVE_NOTICE`, `SOFT_PREFERENCE_MISMATCH`) |
| `severity` | `VARCHAR(10)` | NOT NULL, CHECK IN (`ERROR`, `WARNING`) |
| `reason` | `TEXT` | NOT NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` |

- **Index:** `ix_roster_conflicts_roster_sev` on `(roster_id, severity, conflict_date)`
