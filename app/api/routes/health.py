"""Health check endpoint."""

from fastapi import APIRouter

from app.core.config import settings

router = APIRouter(tags=["Health"])


@router.get("/health", summary="Application health check")
def health_check() -> dict[str, str]:
    """Return a simple status payload confirming the API is running."""
    return {
        "status": "ok",
        "service": settings.app_name,
    }
