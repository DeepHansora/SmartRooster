"""FastAPI application entrypoint for SmartRoster."""

from fastapi import FastAPI

from app.api.routes.health import router as health_router
from app.core.config import settings

app = FastAPI(
    title="SmartRoster API",
    description=(
        "Smart Roster Management System for managing brands, processes, "
        "operational pods, employee availability, and deterministic monthly rosters."
    ),
    version="0.1.0",
)

app.include_router(health_router)
