"""Organization ORM models: pods, brands, processes, and brand-process mappings."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.calendar import (
        BrandHolidayPolicy,
        BrandProcessHolidayPolicy,
        BrandProcessOperatingDay,
    )
    from app.models.employee import Employee, EmployeeBrandProcess
    from app.models.roster import RosterAssignment


class Pod(Base):
    """Logical operational grouping of brands and employees."""

    __tablename__ = "pods"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    code: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    brands: Mapped[list[Brand]] = relationship("Brand", back_populates="pod")
    employees: Mapped[list[Employee]] = relationship("Employee", back_populates="pod")


class Brand(Base):
    """Client brand managed by the operations company."""

    __tablename__ = "brands"
    __table_args__ = (
        CheckConstraint(
            "resource_mode IN ('SINGLE_RESOURCE', 'MULTI_RESOURCE')",
            name="ck_brands_resource_mode",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    pod_id: Mapped[int] = mapped_column(
        ForeignKey("pods.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    code: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    resource_mode: Mapped[str] = mapped_column(String(20), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    pod: Mapped[Pod] = relationship("Pod", back_populates="brands")
    brand_processes: Mapped[list[BrandProcess]] = relationship(
        "BrandProcess", back_populates="brand", cascade="all, delete-orphan"
    )
    holiday_policies: Mapped[list[BrandHolidayPolicy]] = relationship(
        "BrandHolidayPolicy", back_populates="brand", cascade="all, delete-orphan"
    )


class Process(Base):
    """Reusable catalog of operational processes."""

    __tablename__ = "processes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    code: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    brand_processes: Mapped[list[BrandProcess]] = relationship(
        "BrandProcess", back_populates="process"
    )


class BrandProcess(Base):
    """Links a brand to a process with configurable coverage and priority rules."""

    __tablename__ = "brand_processes"
    __table_args__ = (
        UniqueConstraint(
            "brand_id", "process_id", name="uq_brand_processes_brand_process"
        ),
        CheckConstraint("min_staff_required >= 0", name="ck_bp_min_staff_non_negative"),
        CheckConstraint(
            "target_staff IS NULL OR target_staff >= min_staff_required",
            name="ck_bp_target_ge_min",
        ),
        CheckConstraint(
            "max_staff_allowed IS NULL OR max_staff_allowed >= min_staff_required",
            name="ck_bp_max_ge_min",
        ),
        CheckConstraint(
            "target_staff IS NULL OR max_staff_allowed IS NULL "
            "OR target_staff <= max_staff_allowed",
            name="ck_bp_target_le_max",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    brand_id: Mapped[int] = mapped_column(
        ForeignKey("brands.id", ondelete="CASCADE"), nullable=False
    )
    process_id: Mapped[int] = mapped_column(
        ForeignKey("processes.id", ondelete="RESTRICT"), nullable=False
    )
    min_staff_required: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    target_staff: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_staff_allowed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    allow_multi_process_same_employee: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    priority: Mapped[int] = mapped_column(
        Integer, nullable=False, default=100, server_default=text("100")
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    brand: Mapped[Brand] = relationship("Brand", back_populates="brand_processes")
    process: Mapped[Process] = relationship("Process", back_populates="brand_processes")
    operating_days: Mapped[list[BrandProcessOperatingDay]] = relationship(
        "BrandProcessOperatingDay",
        back_populates="brand_process",
        cascade="all, delete-orphan",
    )
    holiday_policies: Mapped[list[BrandProcessHolidayPolicy]] = relationship(
        "BrandProcessHolidayPolicy",
        back_populates="brand_process",
        cascade="all, delete-orphan",
    )
    employee_mappings: Mapped[list[EmployeeBrandProcess]] = relationship(
        "EmployeeBrandProcess",
        back_populates="brand_process",
        cascade="all, delete-orphan",
    )
    roster_assignments: Mapped[list[RosterAssignment]] = relationship(
        "RosterAssignment", back_populates="brand_process"
    )
