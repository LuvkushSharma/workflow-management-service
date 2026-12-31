"""Tenant-scoped Temporal runs and pinned-version schedules."""
from datetime import timedelta
from uuid import uuid4
import asyncio
from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from temporalio.client import Schedule, ScheduleActionStartWorkflow, ScheduleSpec, ScheduleIntervalSpec, SchedulePolicy, ScheduleOverlapPolicy
from temporalio.service import RPCError, RPCStatusCode
from workflow_management.api.dependencies import require_tenant_id
from workflow_management.api.routes.workflows import _get_workflow
from workflow_management.database import get_session
from workflow_management.persistence import WorkflowRepository, get_workflow_repository
from workflow_management.config import settings
from workflow_management.temporal.client import connect_temporal
from workflow_management.temporal.graph import GraphWorkflow, validate_executable

router = APIRouter(prefix='/internal/v1/workflows', tags=['execution'])

class RunRequest(BaseModel):
    input: dict = Field(default_factory=dict)

class ScheduleRequest(BaseModel):
    every_minutes: int = Field(ge=1, le=525600)

async def client():
    try:
        return await asyncio.wait_for(connect_temporal(), 4)
    except Exception as exc:
        raise HTTPException(503, 'Temporal is unavailable. Start the Temporal server.') from exc

def payload(repository: WorkflowRepository, workflow_id, tenant, stack=()):
    if workflow_id in stack:
        raise HTTPException(422, 'Child workflow references cannot contain a cycle')
    item = _get_workflow(repository, workflow_id, tenant)
    version = next((v for v in item.versions if v.status == 'active'), None)
    if version is None: raise HTTPException(409, 'Activate a workflow version first')
    children = {}
    for node in version.definition['nodes']:
        if node['type'] != 'child_workflow':
            continue
        child_id = node.get('config', {}).get('workflow_id')
        if not isinstance(child_id, str) or not child_id:
            raise HTTPException(422, 'Child workflow step needs a workflow_id')
        children[child_id] = payload(repository, child_id, tenant, (*stack, workflow_id))
    result = {'definition': version.definition, 'version': version.version_number, 'child_definitions': children, 'tenant_id': tenant}
    try: validate_executable(version.definition, children)
    except ValueError as exc: raise HTTPException(422, str(exc)) from exc
    return result

def sid(tenant, workflow_id): return f'platform:{tenant}:{workflow_id}'

@router.post('/{workflow_id}/runs', status_code=201)
async def run(workflow_id: str, body: RunRequest, tenant: str = Depends(require_tenant_id), session: Session = Depends(get_session)):
    args = {**payload(get_workflow_repository(session), workflow_id, tenant), 'input': body.input}
    connection = await client()
    handle = await connection.start_workflow(GraphWorkflow.run, args, id=f'{sid(tenant, workflow_id)}:{uuid4()}', task_queue=settings.temporal_task_queue, execution_timeout=timedelta(minutes=10))
    return {'id': handle.id, 'status': 'submitted'}

@router.get('/{workflow_id}/runs/{run_id}')
async def run_detail(workflow_id: str, run_id: str, tenant: str = Depends(require_tenant_id), session: Session = Depends(get_session)):
    _get_workflow(get_workflow_repository(session), workflow_id, tenant)
    if not run_id.startswith(sid(tenant, workflow_id) + ':'): raise HTTPException(404)
    handle = (await client()).get_workflow_handle(run_id)
    desc = await handle.describe()
    result = None
    error = None
    if desc.status.name == 'COMPLETED':
        result = await handle.result()
    elif desc.status.name in {'FAILED', 'TIMED_OUT', 'CANCELED', 'TERMINATED'}:
        try:
            await handle.result()
        except Exception as exc:
            error = str(exc)[:2000]
    return {
        'id': run_id,
        'workflow_id': workflow_id,
        'status': desc.status.name.lower(),
        'started_at': desc.start_time,
        'closed_at': desc.close_time,
        'result': result,
        'error': error,
    }


@router.get('/{workflow_id}/runs')
async def list_runs(
    workflow_id: str,
    tenant: str = Depends(require_tenant_id),
    session: Session = Depends(get_session),
):
    """Read recent executions from Temporal's durable visibility store."""
    _get_workflow(get_workflow_repository(session), workflow_id, tenant)
    prefix = sid(tenant, workflow_id) + ':'
    connection = await client()
    executions = connection.list_workflows(
        query=f'WorkflowId STARTS_WITH "{prefix}"',
        limit=100,
    )
    return [
        {
            'id': execution.id,
            'workflow_id': workflow_id,
            'status': execution.status.name.lower() if execution.status else 'unknown',
            'started_at': execution.start_time,
            'closed_at': execution.close_time,
        }
        async for execution in executions
    ]

@router.post('/{workflow_id}/schedule', status_code=201)
async def schedule(workflow_id: str, body: ScheduleRequest, tenant: str = Depends(require_tenant_id), session: Session = Depends(get_session)):
    args = payload(get_workflow_repository(session), workflow_id, tenant)
    connection = await client()
    try:
        await connection.create_schedule(sid(tenant, workflow_id), Schedule(action=ScheduleActionStartWorkflow(GraphWorkflow.run, args, id=sid(tenant, workflow_id)+':scheduled', task_queue=settings.temporal_task_queue, execution_timeout=timedelta(minutes=10)), spec=ScheduleSpec(intervals=[ScheduleIntervalSpec(every=timedelta(minutes=body.every_minutes))]), policy=SchedulePolicy(overlap=ScheduleOverlapPolicy.SKIP)))
    except Exception as exc: raise HTTPException(409, 'Schedule could not be created; a schedule may already exist') from exc
    return {'paused': False, 'version': args['version']}

@router.get('/{workflow_id}/schedule')
async def get_schedule(workflow_id: str, tenant: str = Depends(require_tenant_id), session: Session = Depends(get_session)):
    _get_workflow(get_workflow_repository(session), workflow_id, tenant)
    try: desc = await (await client()).get_schedule_handle(sid(tenant, workflow_id)).describe()
    except RPCError as exc:
        if exc.status == RPCStatusCode.NOT_FOUND: return {'exists': False}
        raise HTTPException(502, 'Could not read schedule') from exc
    return {'exists': True, 'paused': desc.schedule.state.paused}

@router.post('/{workflow_id}/schedule/{operation}')
async def pause(workflow_id: str, operation: str, tenant: str = Depends(require_tenant_id), session: Session = Depends(get_session)):
    _get_workflow(get_workflow_repository(session), workflow_id, tenant)
    if operation not in {'pause', 'resume'}: raise HTTPException(404)
    handle = (await client()).get_schedule_handle(sid(tenant, workflow_id))
    try:
        if operation == 'pause': await handle.pause(note='Paused from console')
        else: await handle.unpause(note='Resumed from console')
    except RPCError as exc: raise HTTPException(409, 'Create a schedule first') from exc
    return {'exists': True, 'paused': operation == 'pause'}


@router.delete('/{workflow_id}', status_code=status.HTTP_204_NO_CONTENT)
async def delete_workflow(
    workflow_id: str,
    tenant: str = Depends(require_tenant_id),
    session: Session = Depends(get_session),
) -> Response:
    """Delete a tenant's workflow and its Temporal schedule, if one exists."""
    repository = get_workflow_repository(session)
    _get_workflow(repository, workflow_id, tenant)
    try:
        await (await client()).get_schedule_handle(sid(tenant, workflow_id)).delete()
    except RPCError as exc:
        if exc.status != RPCStatusCode.NOT_FOUND:
            raise HTTPException(502, 'Could not remove the workflow schedule') from exc
    except HTTPException:
        raise
    if not repository.delete(workflow_id, tenant):
        raise HTTPException(404, 'Workflow not found')
    return Response(status_code=status.HTTP_204_NO_CONTENT)
