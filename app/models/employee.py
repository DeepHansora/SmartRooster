"""Employee ORM models: profiles, skills, weekly offs, preferences, and leaves."""

from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.organization import Brand, BrandProcess, Pod
    from app.models.roster import RosterAssignment


class Employee(Base):
    """Employee master table."""

    __tablename__ = "employees"
    __table_args__ = (
        CheckConstraint(
            "max_consecutive_work_days >= 1 AND max_consecutive_work_days <= 14",
            name="ck_employees_max_consecutive_days",
        ),
        Index("ix_employees_pod_active", "pod_id", "is_active"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    employee_code: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    pod_id: Mapped[int | None] = mapped_column(
        ForeignKey("pods.id", ondelete="SET NULL"), nullable=True
    )
    designation: Mapped[str | None] = mapped_column(String(100), nullable=True)
    allow_cross_brand_same_day: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    max_consecutive_work_days: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=6, server_default=text("6")
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    joined_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    pod: Mapped[Pod | None] = relationship("Pod", back_populates="employees")
    brand_processes: Mapped[list[EmployeeBrandProcess]] = relationship(
        "EmployeeBrandProcess", back_populates="employee", cascade="all, delete-orphan"
    )
    weekly_offs: Mapped[list[EmployeeWeeklyOff]] = relationship(
        "EmployeeWeeklyOff", back_populates="employee", cascade="all, delete-orphan"
    )
    preference: Mapped[EmployeePreference | None] = relationship(
        "EmployeePreference",
        back_populates="employee",
        uselist=False,
        cascade="all, delete-orphan",
    )
    leave_requests: Mapped[list[LeaveRequest]] = relationship(
        "LeaveRequest", back_populates="employee", cascade="all, delete-orphan"
    )
    roster_assignments: Mapped[list[RosterAssignment]] = relationship(
        "RosterAssignment", back_populates="employee"
    )


class EmployeeBrandProcess(Base):
    """Maps employees to brand-processes they are qualified to handle."""

    __tablename__ = "employee_brand_processes"
    __table_args__ = (
        UniqueConstraint(
            "employee_id", "brand_process_id", name="uq_emp_brand_process"
        ),
        Index("ix_emp_bp_lookup", "brand_process_id", "is_active"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    brand_process_id: Mapped[int] = mapped_column(
        ForeignKey("brand_processes.id", ondelete="CASCADE"), nullable=False
    )
    is_primary: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    skill_rank: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=1, server_default=text("1")
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    employee: Mapped[Employee] = relationship(
        "Employee", back_populates="brand_processes"
    )
    brand_process: Mapped[BrandProcess] = relationship(
        "BrandProcess", back_populates="employee_mappings"
    )


class EmployeeWeeklyOff(Base):
    """Mandatory weekly off days for an employee with effective-date support."""

    __tablename__ = "employee_weekly_offs"
    __table_args__ = (
        UniqueConstraint(
            "employee_id", "day_of_week", "effective_from", name="uq_emp_weekly_off"
        ),
        CheckConstraint(
            "day_of_week >= 0 AND day_of_week <= 6", name="ck_emp_weekly_off_weekday"
        ),
        CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from",
            name="ck_emp_weekly_off_dates",
        ),
        Index(
            "ix_emp_weekly_off_lookup",
            "employee_id",
            "effective_from",
            "effective_to",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    day_of_week: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    effective_from: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        default=date(2000, 1, 1),
        server_default=text("'2000-01-01'"),
    )
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)

    employee: Mapped[Employee] = relationship("Employee", back_populates="weekly_offs")


class EmployeePreference(Base):
    """Soft scheduling preferences for an employee."""

    __tablename__ = "employee_preferences"
    __table_args__ = (
        CheckConstraint(
            "preferred_off_day IS NULL "
            "OR (preferred_off_day >= 0 AND preferred_off_day <= 6)",
            name="ck_emp_pref_off_day",
        ),
        CheckConstraint(
            "max_work_days_per_week_pref IS NULL "
            "OR (max_work_days_per_week_pref >= 1 AND max_work_days_per_week_pref <= 7)",
            name="ck_emp_pref_max_days_week",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    preferred_brand_id: Mapped[int | None] = mapped_column(
        ForeignKey("brands.id", ondelete="SET NULL"), nullable=True
    )
    preferred_off_day: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    max_work_days_per_week_pref: Mapped[int | None] = mapped_column(
        SmallInteger, nullable=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    employee: Mapped[Employee] = relationship("Employee", back_populates="preference")
    preferred_brand: Mapped[Brand | None] = relationship("Brand")


class LeaveRequest(Base):
    """Planned leaves, comp-offs, and sick leaves."""

    __tablename__ = "leave_requests"
    __table_args__ = (
        CheckConstraint(
            "leave_type IN ('PLANNED_LEAVE', 'COMP_OFF', 'SICK_LEAVE')",
            name="ck_leave_requests_type",
        ),
        CheckConstraint("end_date >= start_date", name="ck_leave_requests_dates"),
        CheckConstraint(
            "status IN ('PENDING', 'APPROVED', 'REJECTED', 'CANCELLED')",
            name="ck_leave_requests_status",
        ),
        Index(
            "ix_leave_requests_emp_dates_status",
            "employee_id",
            "status",
            "start_date",
            "end_date",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    leave_type: Mapped[str] = mapped_column(String(20), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="PENDING", server_default=text("'PENDING'")
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    employee: Mapped[Employee] = relationship(
        "Employee", back_populates="leave_requests"
    )
