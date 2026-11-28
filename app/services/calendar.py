"""Service layer for operating days, public holidays, and holiday policy precedence."""

from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from app.models.calendar import (
    BrandHolidayPolicy,
    BrandProcessHolidayPolicy,
    BrandProcessOperatingDay,
    PublicHoliday,
)
from app.repositories.calendar import CalendarRepository
from app.repositories.organization import OrganizationRepository
from app.schemas.calendar import (
    EffectiveHolidayPolicyResponse,
    HolidayPolicyUpsert,
    OperatingDayUpsert,
    PublicHolidayCreate,
)
from app.services.exceptions import BusinessRuleError, ConflictError, NotFoundError

DEFAULT_HOLIDAY_POLICY = "CLOSED"


class CalendarService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = CalendarRepository(db)
        self.org_repo = OrganizationRepository(db)

    def _ensure_brand_process(self, brand_process_id: int):
        bp = self.org_repo.get_brand_process(brand_process_id)
        if bp is None:
            raise NotFoundError(f"BrandProcess {brand_process_id} not found.")
        return bp

    def _ensure_brand(self, brand_id: int):
        brand = self.org_repo.get_brand(brand_id)
        if brand is None:
            raise NotFoundError(f"Brand {brand_id} not found.")
        return brand

    def _ensure_holiday(self, holiday_id: int) -> PublicHoliday:
        holiday = self.repo.get_holiday(holiday_id)
        if holiday is None:
            raise NotFoundError(f"PublicHoliday {holiday_id} not found.")
        return holiday

    # --- Operating Days ---
    def list_operating_days(
        self, brand_process_id: int
    ) -> list[BrandProcessOperatingDay]:
        self._ensure_brand_process(brand_process_id)
        return self.repo.list_operating_days(brand_process_id)

    def upsert_operating_day(
        self, brand_process_id: int, day_of_week: int, data: OperatingDayUpsert
    ) -> BrandProcessOperatingDay:
        if day_of_week < 0 or day_of_week > 6:
            raise BusinessRuleError("day_of_week must be between 0 (Mon) and 6 (Sun).")
        self._ensure_brand_process(brand_process_id)

        existing = self.repo.get_operating_day(brand_process_id, day_of_week)
        if existing is None:
            existing = BrandProcessOperatingDay(
                brand_process_id=brand_process_id,
                day_of_week=day_of_week,
                **data.model_dump(),
            )
        else:
            existing.is_operating = data.is_operating
            existing.min_staff_override = data.min_staff_override
            existing.max_staff_override = data.max_staff_override

        saved = self.repo.save_operating_day(existing)
        self.db.commit()
        self.db.refresh(saved)
        return saved

    # --- Public Holidays ---
    def list_holidays(self) -> list[PublicHoliday]:
        return self.repo.list_holidays()

    def create_holiday(self, data: PublicHolidayCreate) -> PublicHoliday:
        if (
            self.repo.get_holiday_by_date_and_name(data.holiday_date, data.name)
            is not None
        ):
            raise ConflictError(
                f"Public holiday '{data.name}' on {data.holiday_date} already exists."
            )
        holiday = self.repo.create_holiday(PublicHoliday(**data.model_dump()))
        self.db.commit()
        self.db.refresh(holiday)
        return holiday

    def delete_holiday(self, holiday_id: int) -> None:
        holiday = self._ensure_holiday(holiday_id)
        self.repo.delete_holiday(holiday)
        self.db.commit()

    # --- Brand Holiday Policies ---
    def list_brand_holiday_policies(self, brand_id: int) -> list[BrandHolidayPolicy]:
        self._ensure_brand(brand_id)
        return self.repo.list_brand_holiday_policies(brand_id)

    def upsert_brand_holiday_policy(
        self, brand_id: int, holiday_id: int, data: HolidayPolicyUpsert
    ) -> BrandHolidayPolicy:
        self._ensure_brand(brand_id)
        self._ensure_holiday(holiday_id)

        policy = self.repo.get_brand_holiday_policy(brand_id, holiday_id)
        if policy is None:
            policy = BrandHolidayPolicy(
                brand_id=brand_id,
                public_holiday_id=holiday_id,
                **data.model_dump(),
            )
        else:
            policy.policy_type = data.policy_type
            policy.reduced_min_staff = data.reduced_min_staff
            policy.reduced_max_staff = data.reduced_max_staff

        saved = self.repo.save_brand_holiday_policy(policy)
        self.db.commit()
        self.db.refresh(saved)
        return saved

    def delete_brand_holiday_policy(self, brand_id: int, holiday_id: int) -> None:
        policy = self.repo.get_brand_holiday_policy(brand_id, holiday_id)
        if policy is None:
            raise NotFoundError(
                f"BrandHolidayPolicy for brand {brand_id} and holiday {holiday_id} not found."
            )
        self.repo.delete_brand_holiday_policy(policy)
        self.db.commit()

    # --- Brand-Process Holiday Overrides ---
    def list_bp_holiday_policies(
        self, brand_process_id: int
    ) -> list[BrandProcessHolidayPolicy]:
        self._ensure_brand_process(brand_process_id)
        return self.repo.list_bp_holiday_policies(brand_process_id)

    def upsert_bp_holiday_policy(
        self, brand_process_id: int, holiday_id: int, data: HolidayPolicyUpsert
    ) -> BrandProcessHolidayPolicy:
        self._ensure_brand_process(brand_process_id)
        self._ensure_holiday(holiday_id)

        policy = self.repo.get_bp_holiday_policy(brand_process_id, holiday_id)
        if policy is None:
            policy = BrandProcessHolidayPolicy(
                brand_process_id=brand_process_id,
                public_holiday_id=holiday_id,
                **data.model_dump(),
            )
        else:
            policy.policy_type = data.policy_type
            policy.reduced_min_staff = data.reduced_min_staff
            policy.reduced_max_staff = data.reduced_max_staff

        saved = self.repo.save_bp_holiday_policy(policy)
        self.db.commit()
        self.db.refresh(saved)
        return saved

    def delete_bp_holiday_policy(
        self, brand_process_id: int, holiday_id: int
    ) -> None:
        policy = self.repo.get_bp_holiday_policy(brand_process_id, holiday_id)
        if policy is None:
            raise NotFoundError(
                f"BrandProcessHolidayPolicy for brand_process {brand_process_id} "
                f"and holiday {holiday_id} not found."
            )
        self.repo.delete_bp_holiday_policy(policy)
        self.db.commit()

    # --- Hierarchical Policy Resolution ---
    def resolve_holiday_policy(
        self, brand_process_id: int, target_date: date
    ) -> EffectiveHolidayPolicyResponse:
        """Resolve holiday policy with precedence: process override > brand default > CLOSED."""
        bp = self._ensure_brand_process(brand_process_id)
        holiday = self.repo.get_holiday_by_date(target_date)
        if holiday is None:
            return EffectiveHolidayPolicyResponse(
                brand_process_id=brand_process_id,
                holiday_date=target_date,
                is_public_holiday=False,
                policy_type=None,
                source="NOT_A_HOLIDAY",
            )

        bp_policy = self.repo.get_bp_holiday_policy(brand_process_id, holiday.id)
        if bp_policy is not None:
            return EffectiveHolidayPolicyResponse(
                brand_process_id=brand_process_id,
                holiday_date=target_date,
                is_public_holiday=True,
                policy_type=bp_policy.policy_type,
                source="PROCESS_OVERRIDE",
                reduced_min_staff=bp_policy.reduced_min_staff,
                reduced_max_staff=bp_policy.reduced_max_staff,
            )

        brand_policy = self.repo.get_brand_holiday_policy(bp.brand_id, holiday.id)
        if brand_policy is not None:
            return EffectiveHolidayPolicyResponse(
                brand_process_id=brand_process_id,
                holiday_date=target_date,
                is_public_holiday=True,
                policy_type=brand_policy.policy_type,
                source="BRAND_DEFAULT",
                reduced_min_staff=brand_policy.reduced_min_staff,
                reduced_max_staff=brand_policy.reduced_max_staff,
            )

        return EffectiveHolidayPolicyResponse(
            brand_process_id=brand_process_id,
            holiday_date=target_date,
            is_public_holiday=True,
            policy_type=DEFAULT_HOLIDAY_POLICY,
            source="SYSTEM_FALLBACK",
        )
