"""Internal tenant-scoped workflow definition endpoints."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from uuid import uuid4

from workflow_management.api.dependencies import require_tenant_id
from workflow_management.api.schemas import (
    WorkflowCreate,
    WorkflowResponse,
    WorkflowTransition,
    WorkflowVersionCreate,
    WorkflowVersionResponse,
    WorkflowVersionUpdate,
)
from workflow_management.database import get_session
from workflow_management.models import Workflow, WorkflowVersion
from workflow_management.persistence import WorkflowRepository, get_workflow_repository

router = APIRouter(prefix="/internal/v1/workflows", tags=["internal workflows"])


def _get_workflow(
    repository: WorkflowRepository, workflow_id: str, tenant_id: str, *, lock: bool = False
) -> Workflow:
    workflow = repository.get(workflow_id, tenant_id, lock=lock)
    if workflow is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    return workflow


def _get_version(workflow: Workflow, version_number: int) -> WorkflowVersion:
    version = next(
        (item for item in workflow.versions if item.version_number == version_number),
        None,
    )
    if version is None:
        raise HTTPException(status_code=404, detail="Workflow version not found")
    return version


def _version_response(version: WorkflowVersion) -> WorkflowVersionResponse:
    return WorkflowVersionResponse.model_validate(version, from_attributes=True)


def _workflow_response(workflow: Workflow) -> WorkflowResponse:
    return WorkflowResponse(
        id=workflow.id,
        name=workflow.name,
        description=workflow.description,
        created_at=workflow.created_at,
        updated_at=workflow.updated_at,
        versions=[_version_response(version) for version in workflow.versions],
    )


@router.post("", response_model=WorkflowResponse, status_code=status.HTTP_201_CREATED)
def create_workflow(
    request: WorkflowCreate,
    tenant_id: str = Depends(require_tenant_id),
    session: Session = Depends(get_session),
) -> WorkflowResponse:
    """Create a workflow identity with its first draft version."""
    now = datetime.now(UTC)
    workflow_id = str(uuid4())
    workflow = Workflow(
        id=workflow_id,
        tenant_id=tenant_id,
        name=request.name.strip(),
        description=request.description,
        versions=[
            WorkflowVersion(
                id=str(uuid4()),
                workflow_id=workflow_id,
                tenant_id=tenant_id,
                version_number=1,
                status="draft",
                definition=request.definition.model_dump(mode="json"),
                editor_state=request.editor_state,
                created_at=now,
            )
        ],
        created_at=now,
        updated_at=now,
    )
    created = get_workflow_repository(session).insert(workflow)
    return _workflow_response(created)


@router.get("", response_model=list[WorkflowResponse])
def list_workflows(
    tenant_id: str = Depends(require_tenant_id),
    session: Session = Depends(get_session),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[WorkflowResponse]:
    """List only the authenticated tenant's workflows."""
    rows = get_workflow_repository(session).list(tenant_id, limit=limit, offset=offset)
    return [_workflow_response(workflow) for workflow in rows]


@router.get("/{workflow_id}", response_model=WorkflowResponse)
def get_workflow(
    workflow_id: str,
    tenant_id: str = Depends(require_tenant_id),
    session: Session = Depends(get_session),
) -> WorkflowResponse:
    """Return a workflow only when it belongs to the authenticated tenant."""
    return _workflow_response(_get_workflow(get_workflow_repository(session), workflow_id, tenant_id))


@router.post(
    "/{workflow_id}/versions",
    response_model=WorkflowVersionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_version(
    workflow_id: str,
    request: WorkflowVersionCreate,
    tenant_id: str = Depends(require_tenant_id),
    session: Session = Depends(get_session),
) -> WorkflowVersionResponse:
    """Create the next draft version, defaulting to a copy of the latest graph."""
    repository = get_workflow_repository(session)
    workflow = _get_workflow(repository, workflow_id, tenant_id, lock=True)
    latest = max(workflow.versions, key=lambda item: item.version_number)
    new_version = WorkflowVersion(
        id=str(uuid4()),
        workflow_id=workflow.id,
        tenant_id=tenant_id,
        version_number=latest.version_number + 1,
        status="draft",
        definition=(
            request.definition.model_dump(mode="json")
            if request.definition is not None
            else latest.definition
        ),
        editor_state=(request.editor_state if request.editor_state is not None else latest.editor_state),
    )
    workflow.versions.append(new_version)
    workflow.updated_at = datetime.now(UTC)
    if not repository.save(workflow):
        raise HTTPException(status_code=409, detail="Workflow changed concurrently; retry the request")
    return _version_response(new_version)


@router.put(
    "/{workflow_id}/versions/{version_number}",
    response_model=WorkflowVersionResponse,
)
def update_draft_version(
    workflow_id: str,
    version_number: int,
    request: WorkflowVersionUpdate,
    tenant_id: str = Depends(require_tenant_id),
    session: Session = Depends(get_session),
) -> WorkflowVersionResponse:
    """Replace a draft graph; published versions cannot be edited."""
    repository = get_workflow_repository(session)
    workflow = _get_workflow(repository, workflow_id, tenant_id, lock=True)
    version = _get_version(workflow, version_number)
    if version.status != "draft":
        raise HTTPException(status_code=409, detail="Only draft versions can be edited")
    version.definition = request.definition.model_dump(mode="json")
    version.editor_state = request.editor_state
    workflow.updated_at = datetime.now(UTC)
    if not repository.save(workflow):
        raise HTTPException(status_code=409, detail="Workflow changed concurrently; retry the request")
    return _version_response(version)


@router.post(
    "/{workflow_id}/versions/{version_number}/transitions",
    response_model=WorkflowVersionResponse,
)
def transition_version(
    workflow_id: str,
    version_number: int,
    request: WorkflowTransition,
    tenant_id: str = Depends(require_tenant_id),
    session: Session = Depends(get_session),
) -> WorkflowVersionResponse:
    """Apply a legal version transition and retire the prior slot occupant."""
    repository = get_workflow_repository(session)
    workflow = _get_workflow(repository, workflow_id, tenant_id, lock=True)
    version = _get_version(workflow, version_number)
    allowed = {
        "draft": {"active", "shadow", "archived"},
        "active": {"archived"},
        "shadow": {"active", "archived"},
        "archived": set(),
    }
    if request.target_status not in allowed[version.status]:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot transition workflow version from {version.status} to {request.target_status}",
        )

    if request.target_status in {"active", "shadow"}:
        for other in workflow.versions:
            if other.id != version.id and other.status == request.target_status:
                other.status = "archived"

    version.status = request.target_status
    if request.target_status in {"active", "shadow"} and version.activated_at is None:
        version.activated_at = datetime.now(UTC)
    workflow.updated_at = datetime.now(UTC)
    if not repository.save(workflow):
        raise HTTPException(status_code=409, detail="Workflow changed concurrently; retry the request")
    return _version_response(version)

