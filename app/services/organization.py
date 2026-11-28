"""Service layer for pods, brands, processes, and brand-process configurations."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.calendar import BrandProcessOperatingDay
from app.models.organization import Brand, BrandProcess, Pod, Process
from app.repositories.organization import OrganizationRepository
from app.schemas.organization import (
    BrandCreate,
    BrandProcessCreate,
    BrandProcessUpdate,
    BrandUpdate,
    PodCreate,
    PodUpdate,
    ProcessCreate,
    ProcessUpdate,
)
from app.services.exceptions import BusinessRuleError, ConflictError, NotFoundError


class OrganizationService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = OrganizationRepository(db)

    # --- Pods ---
    def list_pods(self, *, active_only: bool = False) -> list[Pod]:
        return self.repo.list_pods(active_only=active_only)

    def list_pods_paginated(
        self, *, active_only: bool = False, page: int, page_size: int
    ) -> tuple[list[Pod], int]:
        return self.repo.list_pods_paginated(
            active_only=active_only, page=page, page_size=page_size
        )

    def get_pod(self, pod_id: int) -> Pod:
        pod = self.repo.get_pod(pod_id)
        if pod is None:
            raise NotFoundError(f"Pod {pod_id} not found.")
        return pod

    def create_pod(self, data: PodCreate) -> Pod:
        if self.repo.get_pod_by_code_or_name(data.code, data.name) is not None:
            raise ConflictError(
                f"Pod with code '{data.code}' or name '{data.name}' already exists."
            )
        pod = self.repo.create_pod(Pod(**data.model_dump()))
        self.db.commit()
        self.db.refresh(pod)
        return pod

    def update_pod(self, pod_id: int, data: PodUpdate) -> Pod:
        pod = self.get_pod(pod_id)
        updates = data.model_dump(exclude_unset=True)
        new_code = updates.get("code", pod.code)
        new_name = updates.get("name", pod.name)
        existing = self.repo.get_pod_by_code_or_name(new_code, new_name)
        if existing is not None and existing.id != pod.id:
            raise ConflictError(
                f"Pod with code '{new_code}' or name '{new_name}' already exists."
            )
        for field, value in updates.items():
            setattr(pod, field, value)
        self.db.commit()
        self.db.refresh(pod)
        return pod

    def deactivate_pod(self, pod_id: int) -> Pod:
        pod = self.get_pod(pod_id)
        pod.is_active = False
        self.db.commit()
        self.db.refresh(pod)
        return pod

    # --- Brands ---
    def list_brands(
        self, *, pod_id: int | None = None, active_only: bool = False
    ) -> list[Brand]:
        return self.repo.list_brands(pod_id=pod_id, active_only=active_only)

    def list_brands_paginated(
        self,
        *,
        pod_id: int | None = None,
        active_only: bool = False,
        page: int,
        page_size: int,
    ) -> tuple[list[Brand], int]:
        return self.repo.list_brands_paginated(
            pod_id=pod_id, active_only=active_only, page=page, page_size=page_size
        )

    def get_brand(self, brand_id: int) -> Brand:
        brand = self.repo.get_brand(brand_id)
        if brand is None:
            raise NotFoundError(f"Brand {brand_id} not found.")
        return brand

    def create_brand(self, data: BrandCreate) -> Brand:
        self.get_pod(data.pod_id)
        if self.repo.get_brand_by_code_or_name(data.code, data.name) is not None:
            raise ConflictError(
                f"Brand with code '{data.code}' or name '{data.name}' already exists."
            )
        brand = self.repo.create_brand(Brand(**data.model_dump()))
        self.db.commit()
        self.db.refresh(brand)
        return brand

    def update_brand(self, brand_id: int, data: BrandUpdate) -> Brand:
        brand = self.get_brand(brand_id)
        updates = data.model_dump(exclude_unset=True)
        if "pod_id" in updates and updates["pod_id"] is not None:
            self.get_pod(updates["pod_id"])
        new_code = updates.get("code", brand.code)
        new_name = updates.get("name", brand.name)
        existing = self.repo.get_brand_by_code_or_name(new_code, new_name)
        if existing is not None and existing.id != brand.id:
            raise ConflictError(
                f"Brand with code '{new_code}' or name '{new_name}' already exists."
            )
        for field, value in updates.items():
            setattr(brand, field, value)
        self.db.commit()
        self.db.refresh(brand)
        return brand

    def deactivate_brand(self, brand_id: int) -> Brand:
        brand = self.get_brand(brand_id)
        brand.is_active = False
        self.db.commit()
        self.db.refresh(brand)
        return brand

    # --- Processes ---
    def list_processes(self, *, active_only: bool = False) -> list[Process]:
        return self.repo.list_processes(active_only=active_only)

    def list_processes_paginated(
        self, *, active_only: bool = False, page: int, page_size: int
    ) -> tuple[list[Process], int]:
        return self.repo.list_processes_paginated(
            active_only=active_only, page=page, page_size=page_size
        )

    def get_process(self, process_id: int) -> Process:
        proc = self.repo.get_process(process_id)
        if proc is None:
            raise NotFoundError(f"Process {process_id} not found.")
        return proc

    def create_process(self, data: ProcessCreate) -> Process:
        if self.repo.get_process_by_code_or_name(data.code, data.name) is not None:
            raise ConflictError(
                f"Process with code '{data.code}' or name '{data.name}' already exists."
            )
        proc = self.repo.create_process(Process(**data.model_dump()))
        self.db.commit()
        self.db.refresh(proc)
        return proc

    def update_process(self, process_id: int, data: ProcessUpdate) -> Process:
        proc = self.get_process(process_id)
        updates = data.model_dump(exclude_unset=True)
        new_code = updates.get("code", proc.code)
        new_name = updates.get("name", proc.name)
        existing = self.repo.get_process_by_code_or_name(new_code, new_name)
        if existing is not None and existing.id != proc.id:
            raise ConflictError(
                f"Process with code '{new_code}' or name '{new_name}' already exists."
            )
        for field, value in updates.items():
            setattr(proc, field, value)
        self.db.commit()
        self.db.refresh(proc)
        return proc

    def deactivate_process(self, process_id: int) -> Process:
        proc = self.get_process(process_id)
        proc.is_active = False
        self.db.commit()
        self.db.refresh(proc)
        return proc

    # --- Brand Processes ---
    def list_brand_processes(
        self,
        *,
        brand_id: int | None = None,
        process_id: int | None = None,
        active_only: bool = False,
    ) -> list[BrandProcess]:
        return self.repo.list_brand_processes(
            brand_id=brand_id, process_id=process_id, active_only=active_only
        )

    def list_brand_processes_paginated(
        self,
        *,
        brand_id: int | None = None,
        process_id: int | None = None,
        active_only: bool = False,
        page: int,
        page_size: int,
    ) -> tuple[list[BrandProcess], int]:
        return self.repo.list_brand_processes_paginated(
            brand_id=brand_id,
            process_id=process_id,
            active_only=active_only,
            page=page,
            page_size=page_size,
        )

    def get_brand_process(self, brand_process_id: int) -> BrandProcess:
        bp = self.repo.get_brand_process(brand_process_id)
        if bp is None:
            raise NotFoundError(f"BrandProcess {brand_process_id} not found.")
        return bp

    def create_brand_process(self, data: BrandProcessCreate) -> BrandProcess:
        self.get_brand(data.brand_id)
        self.get_process(data.process_id)
        if (
            self.repo.get_brand_process_by_pair(data.brand_id, data.process_id)
            is not None
        ):
            raise ConflictError(
                f"Brand {data.brand_id} is already mapped to process {data.process_id}."
            )
        try:
            bp = self.repo.create_brand_process(BrandProcess(**data.model_dump()))
            for day_of_week in range(7):
                self.db.add(
                    BrandProcessOperatingDay(
                        brand_process_id=bp.id,
                        day_of_week=day_of_week,
                        is_operating=True,
                        min_staff_override=None,
                        max_staff_override=None,
                    )
                )
            self.db.commit()
            self.db.refresh(bp)
            return bp
        except Exception:
            self.db.rollback()
            raise

    def update_brand_process(
        self, brand_process_id: int, data: BrandProcessUpdate
    ) -> BrandProcess:
        bp = self.get_brand_process(brand_process_id)
        updates = data.model_dump(exclude_unset=True)

        min_staff = updates.get("min_staff_required", bp.min_staff_required)
        target_staff = updates.get("target_staff", bp.target_staff)
        max_staff = updates.get("max_staff_allowed", bp.max_staff_allowed)

        if target_staff is not None and target_staff < min_staff:
            raise BusinessRuleError("target_staff must be >= min_staff_required.")
        if max_staff is not None and max_staff < min_staff:
            raise BusinessRuleError("max_staff_allowed must be >= min_staff_required.")
        if (
            target_staff is not None
            and max_staff is not None
            and target_staff > max_staff
        ):
            raise BusinessRuleError("target_staff must be <= max_staff_allowed.")

        for field, value in updates.items():
            setattr(bp, field, value)
        self.db.commit()
        self.db.refresh(bp)
        return bp

    def deactivate_brand_process(self, brand_process_id: int) -> BrandProcess:
        bp = self.get_brand_process(brand_process_id)
        bp.is_active = False
        self.db.commit()
        self.db.refresh(bp)
        return bp
