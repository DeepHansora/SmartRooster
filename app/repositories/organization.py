"""Repository for pods, brands, processes, and brand-process configurations."""

from __future__ import annotations

from sqlalchemy import Select, select
from sqlalchemy.orm import Session, joinedload

from app.models.organization import Brand, BrandProcess, Pod, Process
from app.repositories.pagination import paginate_select


class OrganizationRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    # --- Pods ---
    def get_pod(self, pod_id: int) -> Pod | None:
        return self.db.get(Pod, pod_id)

    def get_pod_by_code_or_name(self, code: str, name: str) -> Pod | None:
        return self.db.scalar(
            select(Pod).where((Pod.code == code) | (Pod.name == name))
        )

    def _pods_stmt(self, *, active_only: bool = False) -> Select[tuple[Pod]]:
        stmt = select(Pod).order_by(Pod.id)
        if active_only:
            stmt = stmt.where(Pod.is_active.is_(True))
        return stmt

    def list_pods(self, *, active_only: bool = False) -> list[Pod]:
        return list(self.db.scalars(self._pods_stmt(active_only=active_only)).all())

    def list_pods_paginated(
        self, *, active_only: bool = False, page: int, page_size: int
    ) -> tuple[list[Pod], int]:
        return paginate_select(
            self.db, self._pods_stmt(active_only=active_only), page=page, page_size=page_size
        )

    def create_pod(self, pod: Pod) -> Pod:
        self.db.add(pod)
        self.db.flush()
        self.db.refresh(pod)
        return pod

    # --- Brands ---
    def get_brand(self, brand_id: int) -> Brand | None:
        return self.db.get(Brand, brand_id)

    def get_brand_by_code_or_name(self, code: str, name: str) -> Brand | None:
        return self.db.scalar(
            select(Brand).where((Brand.code == code) | (Brand.name == name))
        )

    def _brands_stmt(
        self, *, pod_id: int | None = None, active_only: bool = False
    ) -> Select[tuple[Brand]]:
        stmt = select(Brand).order_by(Brand.id)
        if pod_id is not None:
            stmt = stmt.where(Brand.pod_id == pod_id)
        if active_only:
            stmt = stmt.where(Brand.is_active.is_(True))
        return stmt

    def list_brands(
        self, *, pod_id: int | None = None, active_only: bool = False
    ) -> list[Brand]:
        return list(
            self.db.scalars(self._brands_stmt(pod_id=pod_id, active_only=active_only)).all()
        )

    def list_brands_paginated(
        self,
        *,
        pod_id: int | None = None,
        active_only: bool = False,
        page: int,
        page_size: int,
    ) -> tuple[list[Brand], int]:
        return paginate_select(
            self.db,
            self._brands_stmt(pod_id=pod_id, active_only=active_only),
            page=page,
            page_size=page_size,
        )

    def create_brand(self, brand: Brand) -> Brand:
        self.db.add(brand)
        self.db.flush()
        self.db.refresh(brand)
        return brand

    # --- Processes ---
    def get_process(self, process_id: int) -> Process | None:
        return self.db.get(Process, process_id)

    def get_process_by_code_or_name(self, code: str, name: str) -> Process | None:
        return self.db.scalar(
            select(Process).where((Process.code == code) | (Process.name == name))
        )

    def _processes_stmt(self, *, active_only: bool = False) -> Select[tuple[Process]]:
        stmt = select(Process).order_by(Process.id)
        if active_only:
            stmt = stmt.where(Process.is_active.is_(True))
        return stmt

    def list_processes(self, *, active_only: bool = False) -> list[Process]:
        return list(self.db.scalars(self._processes_stmt(active_only=active_only)).all())

    def list_processes_paginated(
        self, *, active_only: bool = False, page: int, page_size: int
    ) -> tuple[list[Process], int]:
        return paginate_select(
            self.db,
            self._processes_stmt(active_only=active_only),
            page=page,
            page_size=page_size,
        )

    def create_process(self, process: Process) -> Process:
        self.db.add(process)
        self.db.flush()
        self.db.refresh(process)
        return process

    # --- Brand Processes ---
    def get_brand_process(self, brand_process_id: int) -> BrandProcess | None:
        return self.db.scalar(
            select(BrandProcess)
            .options(joinedload(BrandProcess.brand), joinedload(BrandProcess.process))
            .where(BrandProcess.id == brand_process_id)
        )

    def get_brand_process_by_pair(
        self, brand_id: int, process_id: int
    ) -> BrandProcess | None:
        return self.db.scalar(
            select(BrandProcess).where(
                BrandProcess.brand_id == brand_id,
                BrandProcess.process_id == process_id,
            )
        )

    def _brand_processes_stmt(
        self,
        *,
        brand_id: int | None = None,
        process_id: int | None = None,
        active_only: bool = False,
    ) -> Select[tuple[BrandProcess]]:
        stmt = select(BrandProcess).order_by(BrandProcess.priority, BrandProcess.id)
        if brand_id is not None:
            stmt = stmt.where(BrandProcess.brand_id == brand_id)
        if process_id is not None:
            stmt = stmt.where(BrandProcess.process_id == process_id)
        if active_only:
            stmt = stmt.where(BrandProcess.is_active.is_(True))
        return stmt

    def list_brand_processes(
        self,
        *,
        brand_id: int | None = None,
        process_id: int | None = None,
        active_only: bool = False,
    ) -> list[BrandProcess]:
        return list(
            self.db.scalars(
                self._brand_processes_stmt(
                    brand_id=brand_id, process_id=process_id, active_only=active_only
                )
            ).all()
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
        return paginate_select(
            self.db,
            self._brand_processes_stmt(
                brand_id=brand_id, process_id=process_id, active_only=active_only
            ),
            page=page,
            page_size=page_size,
        )

    def create_brand_process(self, bp: BrandProcess) -> BrandProcess:
        self.db.add(bp)
        self.db.flush()
        self.db.refresh(bp)
        return bp
