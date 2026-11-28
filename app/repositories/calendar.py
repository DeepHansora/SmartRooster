"""Repository for operating days, public holidays, and holiday policies."""

from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.calendar import (
    BrandHolidayPolicy,
    BrandProcessHolidayPolicy,
    BrandProcessOperatingDay,
    PublicHoliday,
)


class CalendarRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    # --- Operating Days ---
    def list_operating_days(
        self, brand_process_id: int
    ) -> list[BrandProcessOperatingDay]:
        return list(
            self.db.scalars(
                select(BrandProcessOperatingDay)
                .where(BrandProcessOperatingDay.brand_process_id == brand_process_id)
                .order_by(BrandProcessOperatingDay.day_of_week)
            ).all()
        )

    def get_operating_day(
        self, brand_process_id: int, day_of_week: int
    ) -> BrandProcessOperatingDay | None:
        return self.db.scalar(
            select(BrandProcessOperatingDay).where(
                BrandProcessOperatingDay.brand_process_id == brand_process_id,
                BrandProcessOperatingDay.day_of_week == day_of_week,
            )
        )

    def save_operating_day(
        self, operating_day: BrandProcessOperatingDay
    ) -> BrandProcessOperatingDay:
        self.db.add(operating_day)
        self.db.flush()
        self.db.refresh(operating_day)
        return operating_day

    # --- Public Holidays ---
    def get_holiday(self, holiday_id: int) -> PublicHoliday | None:
        return self.db.get(PublicHoliday, holiday_id)

    def get_holiday_by_date_and_name(
        self, holiday_date: date, name: str
    ) -> PublicHoliday | None:
        return self.db.scalar(
            select(PublicHoliday).where(
                PublicHoliday.holiday_date == holiday_date,
                PublicHoliday.name == name,
            )
        )

    def get_holiday_by_date(self, holiday_date: date) -> PublicHoliday | None:
        return self.db.scalar(
            select(PublicHoliday)
            .where(PublicHoliday.holiday_date == holiday_date)
            .order_by(PublicHoliday.id)
        )

    def list_holidays(self) -> list[PublicHoliday]:
        return list(
            self.db.scalars(
                select(PublicHoliday).order_by(
                    PublicHoliday.holiday_date, PublicHoliday.id
                )
            ).all()
        )

    def create_holiday(self, holiday: PublicHoliday) -> PublicHoliday:
        self.db.add(holiday)
        self.db.flush()
        self.db.refresh(holiday)
        return holiday

    def delete_holiday(self, holiday: PublicHoliday) -> None:
        self.db.delete(holiday)
        self.db.flush()

    # --- Brand Holiday Policies ---
    def get_brand_holiday_policy(
        self, brand_id: int, public_holiday_id: int
    ) -> BrandHolidayPolicy | None:
        return self.db.scalar(
            select(BrandHolidayPolicy).where(
                BrandHolidayPolicy.brand_id == brand_id,
                BrandHolidayPolicy.public_holiday_id == public_holiday_id,
            )
        )

    def list_brand_holiday_policies(self, brand_id: int) -> list[BrandHolidayPolicy]:
        return list(
            self.db.scalars(
                select(BrandHolidayPolicy)
                .where(BrandHolidayPolicy.brand_id == brand_id)
                .order_by(BrandHolidayPolicy.public_holiday_id)
            ).all()
        )

    def save_brand_holiday_policy(
        self, policy: BrandHolidayPolicy
    ) -> BrandHolidayPolicy:
        self.db.add(policy)
        self.db.flush()
        self.db.refresh(policy)
        return policy

    def delete_brand_holiday_policy(self, policy: BrandHolidayPolicy) -> None:
        self.db.delete(policy)
        self.db.flush()

    # --- Brand-Process Holiday Policies ---
    def get_bp_holiday_policy(
        self, brand_process_id: int, public_holiday_id: int
    ) -> BrandProcessHolidayPolicy | None:
        return self.db.scalar(
            select(BrandProcessHolidayPolicy).where(
                BrandProcessHolidayPolicy.brand_process_id == brand_process_id,
                BrandProcessHolidayPolicy.public_holiday_id == public_holiday_id,
            )
        )

    def list_bp_holiday_policies(
        self, brand_process_id: int
    ) -> list[BrandProcessHolidayPolicy]:
        return list(
            self.db.scalars(
                select(BrandProcessHolidayPolicy)
                .where(
                    BrandProcessHolidayPolicy.brand_process_id == brand_process_id
                )
                .order_by(BrandProcessHolidayPolicy.public_holiday_id)
            ).all()
        )

    def save_bp_holiday_policy(
        self, policy: BrandProcessHolidayPolicy
    ) -> BrandProcessHolidayPolicy:
        self.db.add(policy)
        self.db.flush()
        self.db.refresh(policy)
        return policy

    def delete_bp_holiday_policy(self, policy: BrandProcessHolidayPolicy) -> None:
        self.db.delete(policy)
        self.db.flush()
