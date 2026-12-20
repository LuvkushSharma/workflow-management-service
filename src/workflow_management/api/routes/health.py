"""Process health and readiness endpoints."""

from fastapi import APIRouter

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict[str, str]:
    """Confirm that the HTTP process is responding."""
    return {"status": "ok"}


@router.get("/ready")
async def ready() -> dict[str, str]:
    """Report process readiness for this initial service scaffold."""
    return {"status": "ready"}

