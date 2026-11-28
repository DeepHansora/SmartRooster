"""Calendar ORM models: operating days, public holidays, and holiday policies."""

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
    from app.models.organization import Brand, BrandProcess


class BrandProcessOperatingDay(Base):
    """Day-of-week operating schedule and optional coverage overrides per brand-process."""

    __tablename__ = "brand_process_operating_days"
    __table_args__ = (
        UniqueConstraint(
            "brand_process_id", "day_of_week", name="uq_bp_operating_day"
        ),
        CheckConstraint(
            "day_of_week >= 0 AND day_of_week <= 6", name="ck_bp_op_day_weekday"
        ),
        CheckConstraint(
            "min_staff_override IS NULL OR min_staff_override >= 0",
            name="ck_bp_op_day_min_non_negative",
        ),
        CheckConstraint(
            "max_staff_override IS NULL OR max_staff_override >= 0",
            name="ck_bp_op_day_max_non_negative",
        ),
        CheckConstraint(
            "max_staff_override IS NULL OR min_staff_override IS NULL "
            "OR max_staff_override >= min_staff_override",
            name="ck_bp_op_day_min_le_max",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    brand_process_id: Mapped[int] = mapped_column(
        ForeignKey("brand_processes.id", ondelete="CASCADE"), nullable=False
    )
    day_of_week: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    is_operating: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    min_staff_override: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_staff_override: Mapped[int | None] = mapped_column(Integer, nullable=True)

    brand_process: Mapped[BrandProcess] = relationship(
        "BrandProcess", back_populates="operating_days"
    )


class PublicHoliday(Base):
    """Master calendar of public holidays."""

    __tablename__ = "public_holidays"
    __table_args__ = (
        UniqueConstraint(
            "holiday_date", "name", name="uq_public_holidays_date_name"
        ),
        Index("ix_public_holidays_date", "holiday_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    holiday_date: Mapped[date] = mapped_column(Date, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    brand_policies: Mapped[list[BrandHolidayPolicy]] = relationship(
        "BrandHolidayPolicy",
        back_populates="public_holiday",
        cascade="all, delete-orphan",
    )
    brand_process_policies: Mapped[list[BrandProcessHolidayPolicy]] = relationship(
        "BrandProcessHolidayPolicy",
        back_populates="public_holiday",
        cascade="all, delete-orphan",
    )


class BrandHolidayPolicy(Base):
    """Brand-level default rules for public holidays."""

    __tablename__ = "brand_holiday_policies"
    __table_args__ = (
        UniqueConstraint(
            "brand_id", "public_holiday_id", name="uq_brand_holiday_policy"
        ),
        CheckConstraint(
            "policy_type IN ('CLOSED', 'OPEN_NORMAL', 'OPEN_REDUCED')",
            name="ck_brand_holiday_policy_type",
        ),
        CheckConstraint(
            "reduced_min_staff IS NULL OR reduced_min_staff >= 0",
            name="ck_brand_holiday_min_non_negative",
        ),
        CheckConstraint(
            "reduced_max_staff IS NULL OR reduced_max_staff >= 0",
            name="ck_brand_holiday_max_non_negative",
        ),
        CheckConstraint(
            "reduced_max_staff IS NULL OR reduced_min_staff IS NULL "
            "OR reduced_max_staff >= reduced_min_staff",
            name="ck_brand_holiday_reduced_bounds",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    brand_id: Mapped[int] = mapped_column(
        ForeignKey("brands.id", ondelete="CASCADE"), nullable=False
    )
    public_holiday_id: Mapped[int] = mapped_column(
        ForeignKey("public_holidays.id", ondelete="CASCADE"), nullable=False
    )
    policy_type: Mapped[str] = mapped_column(String(20), nullable=False)
    reduced_min_staff: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reduced_max_staff: Mapped[int | None] = mapped_column(Integer, nullable=True)

    brand: Mapped[Brand] = relationship("Brand", back_populates="holiday_policies")
    public_holiday: Mapped[PublicHoliday] = relationship(
        "PublicHoliday", back_populates="brand_policies"
    )


class BrandProcessHolidayPolicy(Base):
    """Brand-process-specific overrides for public holidays."""

    __tablename__ = "brand_process_holiday_policies"
    __table_args__ = (
        UniqueConstraint(
            "brand_process_id", "public_holiday_id", name="uq_bp_holiday_policy"
        ),
        CheckConstraint(
            "policy_type IN ('CLOSED', 'OPEN_NORMAL', 'OPEN_REDUCED')",
            name="ck_bp_holiday_policy_type",
        ),
        CheckConstraint(
            "reduced_min_staff IS NULL OR reduced_min_staff >= 0",
            name="ck_bp_holiday_min_non_negative",
        ),
        CheckConstraint(
            "reduced_max_staff IS NULL OR reduced_max_staff >= 0",
            name="ck_bp_holiday_max_non_negative",
        ),
        CheckConstraint(
            "reduced_max_staff IS NULL OR reduced_min_staff IS NULL "
            "OR reduced_max_staff >= reduced_min_staff",
            name="ck_bp_holiday_reduced_bounds",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    brand_process_id: Mapped[int] = mapped_column(
        ForeignKey("brand_processes.id", ondelete="CASCADE"), nullable=False
    )
    public_holiday_id: Mapped[int] = mapped_column(
        ForeignKey("public_holidays.id", ondelete="CASCADE"), nullable=False
    )
    policy_type: Mapped[str] = mapped_column(String(20), nullable=False)
    reduced_min_staff: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reduced_max_staff: Mapped[int | None] = mapped_column(Integer, nullable=True)

    brand_process: Mapped[BrandProcess] = relationship(
        "BrandProcess", back_populates="holiday_policies"
    )
    public_holiday: Mapped[PublicHoliday] = relationship(
        "PublicHoliday", back_populates="brand_process_policies"
    )
