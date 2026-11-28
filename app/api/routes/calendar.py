"""FastAPI routes for operating days, public holidays, and holiday policies."""

from datetime import date

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.calendar import (
    BrandHolidayPolicyResponse,
    BrandProcessHolidayPolicyResponse,
    EffectiveHolidayPolicyResponse,
    HolidayPolicyUpsert,
    OperatingDayResponse,
    OperatingDayUpsert,
    PublicHolidayCreate,
    PublicHolidayResponse,
)
from app.services.calendar import CalendarService

router = APIRouter(prefix="/api/calendar", tags=["Calendar"])


@router.get(
    "/brand-processes/{brand_process_id}/operating-days",
    response_model=list[OperatingDayResponse],
)
def list_operating_days(
    brand_process_id: int, db: Session = Depends(get_db)
) -> list[OperatingDayResponse]:
    return CalendarService(db).list_operating_days(brand_process_id)


@router.put(
    "/brand-processes/{brand_process_id}/operating-days/{day_of_week}",
    response_model=OperatingDayResponse,
)
def upsert_operating_day(
    brand_process_id: int,
    day_of_week: int,
    data: OperatingDayUpsert,
    db: Session = Depends(get_db),
) -> OperatingDayResponse:
    return CalendarService(db).upsert_operating_day(
        brand_process_id, day_of_week, data
    )


@router.get("/holidays", response_model=list[PublicHolidayResponse])
def list_holidays(db: Session = Depends(get_db)) -> list[PublicHolidayResponse]:
    return CalendarService(db).list_holidays()


@router.post(
    "/holidays",
    response_model=PublicHolidayResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_holiday(
    data: PublicHolidayCreate, db: Session = Depends(get_db)
) -> PublicHolidayResponse:
    return CalendarService(db).create_holiday(data)


@router.delete("/holidays/{holiday_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_holiday(holiday_id: int, db: Session = Depends(get_db)) -> None:
    CalendarService(db).delete_holiday(holiday_id)


@router.get(
    "/brands/{brand_id}/holiday-policies",
    response_model=list[BrandHolidayPolicyResponse],
)
def list_brand_holiday_policies(
    brand_id: int, db: Session = Depends(get_db)
) -> list[BrandHolidayPolicyResponse]:
    return CalendarService(db).list_brand_holiday_policies(brand_id)


@router.put(
    "/brands/{brand_id}/holiday-policies/{holiday_id}",
    response_model=BrandHolidayPolicyResponse,
)
def upsert_brand_holiday_policy(
    brand_id: int,
    holiday_id: int,
    data: HolidayPolicyUpsert,
    db: Session = Depends(get_db),
) -> BrandHolidayPolicyResponse:
    return CalendarService(db).upsert_brand_holiday_policy(
        brand_id, holiday_id, data
    )


@router.delete(
    "/brands/{brand_id}/holiday-policies/{holiday_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_brand_holiday_policy(
    brand_id: int, holiday_id: int, db: Session = Depends(get_db)
) -> None:
    CalendarService(db).delete_brand_holiday_policy(brand_id, holiday_id)


@router.get(
    "/brand-processes/{brand_process_id}/holiday-policies",
    response_model=list[BrandProcessHolidayPolicyResponse],
)
def list_bp_holiday_policies(
    brand_process_id: int, db: Session = Depends(get_db)
) -> list[BrandProcessHolidayPolicyResponse]:
    return CalendarService(db).list_bp_holiday_policies(brand_process_id)


@router.put(
    "/brand-processes/{brand_process_id}/holiday-policies/{holiday_id}",
    response_model=BrandProcessHolidayPolicyResponse,
)
def upsert_bp_holiday_policy(
    brand_process_id: int,
    holiday_id: int,
    data: HolidayPolicyUpsert,
    db: Session = Depends(get_db),
) -> BrandProcessHolidayPolicyResponse:
    return CalendarService(db).upsert_bp_holiday_policy(
        brand_process_id, holiday_id, data
    )


@router.delete(
    "/brand-processes/{brand_process_id}/holiday-policies/{holiday_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_bp_holiday_policy(
    brand_process_id: int, holiday_id: int, db: Session = Depends(get_db)
) -> None:
    CalendarService(db).delete_bp_holiday_policy(brand_process_id, holiday_id)


@router.get(
    "/brand-processes/{brand_process_id}/effective-holiday-policy",
    response_model=EffectiveHolidayPolicyResponse,
)
def resolve_effective_holiday_policy(
    brand_process_id: int,
    holiday_date: date = Query(...),
    db: Session = Depends(get_db),
) -> EffectiveHolidayPolicyResponse:
    return CalendarService(db).resolve_holiday_policy(brand_process_id, holiday_date)
