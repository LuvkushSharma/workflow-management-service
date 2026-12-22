"""FastAPI application entry point."""

from fastapi import FastAPI

from workflow_management.config import settings
from workflow_management.api.routes.health import router as health_router
from workflow_management.api.routes.workflows import router as workflows_router

app = FastAPI(
    title=settings.app_name,
    description=(
        "Internal control plane for versioned workflows, schedules, "
        "and durable Temporal execution."
    ),
    version="0.1.0",
)

app.include_router(health_router)
app.include_router(workflows_router)


from workflow_management.api.routes.execution import router as execution_router
app.include_router(execution_router)
