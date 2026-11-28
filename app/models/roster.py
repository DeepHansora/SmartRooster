"""Roster ORM models: company-wide rosters, daily assignments, and conflicts."""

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
    from app.models.employee import Employee
    from app.models.organization import Brand, BrandProcess


class Roster(Base):
    """Company-wide monthly roster header supporting draft and published versioning."""

    __tablename__ = "rosters"
    __table_args__ = (
        UniqueConstraint("year", "month", "version", name="uq_roster_period_version"),
        CheckConstraint("year >= 2020", name="ck_rosters_year"),
        CheckConstraint("month >= 1 AND month <= 12", name="ck_rosters_month"),
        CheckConstraint(
            "status IN ('DRAFT', 'PUBLISHED', 'ARCHIVED')",
            name="ck_rosters_status",
        ),
        Index(
            "uq_one_published_roster_per_period",
            "year",
            "month",
            unique=True,
            postgresql_where=text("status = 'PUBLISHED'"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    year: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    month: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="DRAFT", server_default=text("'DRAFT'")
    )
    parent_roster_id: Mapped[int | None] = mapped_column(
        ForeignKey("rosters.id", ondelete="SET NULL"), nullable=True
    )
    has_blocking_conflicts: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    generated_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    published_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    parent_roster: Mapped[Roster | None] = relationship(
        "Roster", remote_side="Roster.id"
    )
    assignments: Mapped[list[RosterAssignment]] = relationship(
        "RosterAssignment", back_populates="roster", cascade="all, delete-orphan"
    )
    conflicts: Mapped[list[RosterConflict]] = relationship(
        "RosterConflict", back_populates="roster", cascade="all, delete-orphan"
    )


class RosterAssignment(Base):
    """Individual daily employee assignment within a roster."""

    __tablename__ = "roster_assignments"
    __table_args__ = (
        UniqueConstraint(
            "roster_id",
            "employee_id",
            "assignment_date",
            "brand_process_id",
            name="uq_roster_assignment_emp_date_bp",
        ),
        CheckConstraint(
            "assignment_source IN ('AUTO', 'MANUAL')",
            name="ck_roster_assignments_source",
        ),
        Index("ix_roster_assignments_roster_date", "roster_id", "assignment_date"),
        Index(
            "ix_roster_assignments_roster_emp",
            "roster_id",
            "employee_id",
            "assignment_date",
        ),
        Index(
            "ix_roster_assignments_roster_bp",
            "roster_id",
            "brand_process_id",
            "assignment_date",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    roster_id: Mapped[int] = mapped_column(
        ForeignKey("rosters.id", ondelete="CASCADE"), nullable=False
    )
    assignment_date: Mapped[date] = mapped_column(Date, nullable=False)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False
    )
    brand_process_id: Mapped[int] = mapped_column(
        ForeignKey("brand_processes.id", ondelete="RESTRICT"), nullable=False
    )
    assignment_source: Mapped[str] = mapped_column(
        String(20), nullable=False, default="AUTO", server_default=text("'AUTO'")
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    roster: Mapped[Roster] = relationship("Roster", back_populates="assignments")
    employee: Mapped[Employee] = relationship(
        "Employee", back_populates="roster_assignments"
    )
    brand_process: Mapped[BrandProcess] = relationship(
        "BrandProcess", back_populates="roster_assignments"
    )


class RosterConflict(Base):
    """Persisted validation results (conflicts and coverage gaps) for a roster."""

    __tablename__ = "roster_conflicts"
    __table_args__ = (
        CheckConstraint(
            "severity IN ('ERROR', 'WARNING')",
            name="ck_roster_conflicts_severity",
        ),
        Index(
            "ix_roster_conflicts_roster_sev",
            "roster_id",
            "severity",
            "conflict_date",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    roster_id: Mapped[int] = mapped_column(
        ForeignKey("rosters.id", ondelete="CASCADE"), nullable=False
    )
    conflict_date: Mapped[date] = mapped_column(Date, nullable=False)
    brand_id: Mapped[int | None] = mapped_column(
        ForeignKey("brands.id", ondelete="CASCADE"), nullable=True
    )
    brand_process_id: Mapped[int | None] = mapped_column(
        ForeignKey("brand_processes.id", ondelete="CASCADE"), nullable=True
    )
    employee_id: Mapped[int | None] = mapped_column(
        ForeignKey("employees.id", ondelete="SET NULL"), nullable=True
    )
    conflict_type: Mapped[str] = mapped_column(String(40), nullable=False)
    severity: Mapped[str] = mapped_column(String(10), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    roster: Mapped[Roster] = relationship("Roster", back_populates="conflicts")
    brand: Mapped[Brand | None] = relationship("Brand")
    brand_process: Mapped[BrandProcess | None] = relationship("BrandProcess")
    employee: Mapped[Employee | None] = relationship("Employee")
