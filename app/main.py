"""FastAPI application entrypoint for SmartRoster."""

from pathlib import Path

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes.brand_processes import router as brand_processes_router
from app.api.routes.brands import router as brands_router
from app.api.routes.calendar import router as calendar_router
from app.api.routes.employees import router as employees_router
from app.api.routes.health import router as health_router
from app.api.routes.leaves import router as leaves_router
from app.api.routes.pods import router as pods_router
from app.api.routes.processes import router as processes_router
from app.api.routes.rosters import router as rosters_router
from app.api.routes.ui import router as ui_router
from app.services.exceptions import BusinessRuleError, ConflictError, NotFoundError

app = FastAPI(
    title="SmartRoster API",
    description=(
        "Smart Roster Management System for managing brands, processes, "
        "operational pods, employee availability, and deterministic monthly rosters."
    ),
    version="0.1.0",
)


@app.exception_handler(NotFoundError)
def handle_not_found(_request: Request, exc: NotFoundError) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_404_NOT_FOUND,
        content={"detail": str(exc)},
    )


@app.exception_handler(ConflictError)
def handle_conflict(_request: Request, exc: ConflictError) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_409_CONFLICT,
        content={"detail": str(exc)},
    )


@app.exception_handler(BusinessRuleError)
def handle_business_rule(_request: Request, exc: BusinessRuleError) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content={"detail": str(exc)},
    )


STATIC_DIR = Path(__file__).resolve().parent / "static"
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

app.include_router(ui_router)
app.include_router(health_router)
app.include_router(pods_router)
app.include_router(brands_router)
app.include_router(processes_router)
app.include_router(brand_processes_router)
app.include_router(calendar_router)
app.include_router(employees_router)
app.include_router(leaves_router)
app.include_router(rosters_router)
