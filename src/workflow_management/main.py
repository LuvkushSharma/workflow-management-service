"""FastAPI application entry point."""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from workflow_management.config import settings
from workflow_management.database import SessionFactory
from workflow_management.persistence import get_workflow_repository
from workflow_management.api.routes.health import router as health_router
from workflow_management.api.routes.workflows import router as workflows_router

@asynccontextmanager
async def lifespan(_app: FastAPI):  # type: ignore[no-untyped-def]
    if settings.app_env.strip().casefold() != "local" and settings.workflow_storage_provider.strip().casefold() != "mongodb":
        raise RuntimeError("Hosted Workflow Management requires WORKFLOW_STORAGE_PROVIDER=mongodb")
    session = SessionFactory()
    repository = get_workflow_repository(session)
    try:
        repository.check_connection()
        yield
    finally:
        session.close()
        close = getattr(repository, "close", None)
        if close is not None:
            close()


app = FastAPI(
    title=settings.app_name,
    description=(
        "Internal control plane for versioned workflows, schedules, "
        "and durable Temporal execution."
    ),
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(health_router)
app.include_router(workflows_router)


from workflow_management.api.routes.execution import router as execution_router
app.include_router(execution_router)
