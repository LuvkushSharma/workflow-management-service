"""Tenant-scoped Temporal runs and pinned-version schedules."""
from datetime import timedelta
from uuid import uuid4
import asyncio
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from temporalio.client import Client, Schedule, ScheduleActionStartWorkflow, ScheduleSpec, ScheduleIntervalSpec, SchedulePolicy, ScheduleOverlapPolicy
from temporalio.service import RPCError, RPCStatusCode
from workflow_management.api.dependencies import require_tenant_id
from workflow_management.api.routes.workflows import _get_workflow
from workflow_management.database import get_session
from workflow_management.config import settings
from workflow_management.temporal.graph import GraphWorkflow, validate_executable

router = APIRouter(prefix='/internal/v1/workflows', tags=['execution'])

class RunRequest(BaseModel):
    input: dict = Field(default_factory=dict)

class ScheduleRequest(BaseModel):
    every_minutes: int = Field(ge=1, le=525600)

async def client():
    try:
        return await asyncio.wait_for(Client.connect(settings.temporal_address, namespace=settings.temporal_namespace), 4)
    except Exception as exc:
        raise HTTPException(503, 'Temporal is unavailable. Start the Temporal server.') from exc

def payload(session, workflow_id, tenant):
    item = _get_workflow(session, workflow_id, tenant)
    version = next((v for v in item.versions if v.status == 'active'), None)
    if version is None: raise HTTPException(409, 'Activate a workflow version first')
    try: validate_executable(version.definition)
    except ValueError as exc: raise HTTPException(422, str(exc)) from exc
    return {'definition': version.definition, 'version': version.version_number}

def sid(tenant, workflow_id): return f'platform:{tenant}:{workflow_id}'

@router.post('/{workflow_id}/runs', status_code=201)
async def run(workflow_id: str, body: RunRequest, tenant: str = Depends(require_tenant_id), session: Session = Depends(get_session)):
    args = {**payload(session, workflow_id, tenant), 'input': body.input}
    connection = await client()
    handle = await connection.start_workflow(GraphWorkflow.run, args, id=f'{sid(tenant, workflow_id)}:{uuid4()}', task_queue=settings.temporal_task_queue, execution_timeout=timedelta(minutes=10))
    return {'id': handle.id, 'status': 'submitted'}

@router.get('/{workflow_id}/runs/{run_id}')
async def run_detail(workflow_id: str, run_id: str, tenant: str = Depends(require_tenant_id), session: Session = Depends(get_session)):
    _get_workflow(session, workflow_id, tenant)
    if not run_id.startswith(sid(tenant, workflow_id) + ':'): raise HTTPException(404)
    handle = (await client()).get_workflow_handle(run_id)
    desc = await handle.describe()
    result = await handle.result() if desc.status.name == 'COMPLETED' else None
    return {'id': run_id, 'status': desc.status.name, 'result': result}

@router.post('/{workflow_id}/schedule', status_code=201)
async def schedule(workflow_id: str, body: ScheduleRequest, tenant: str = Depends(require_tenant_id), session: Session = Depends(get_session)):
    args = payload(session, workflow_id, tenant)
    connection = await client()
    try:
        await connection.create_schedule(sid(tenant, workflow_id), Schedule(action=ScheduleActionStartWorkflow(GraphWorkflow.run, args, id=sid(tenant, workflow_id)+':scheduled', task_queue=settings.temporal_task_queue, execution_timeout=timedelta(minutes=10)), spec=ScheduleSpec(intervals=[ScheduleIntervalSpec(every=timedelta(minutes=body.every_minutes))]), policy=SchedulePolicy(overlap=ScheduleOverlapPolicy.SKIP)))
    except Exception as exc: raise HTTPException(409, 'Schedule could not be created; a schedule may already exist') from exc
    return {'paused': False, 'version': args['version']}

@router.get('/{workflow_id}/schedule')
async def get_schedule(workflow_id: str, tenant: str = Depends(require_tenant_id), session: Session = Depends(get_session)):
    _get_workflow(session, workflow_id, tenant)
    try: desc = await (await client()).get_schedule_handle(sid(tenant, workflow_id)).describe()
    except RPCError as exc:
        if exc.status == RPCStatusCode.NOT_FOUND: return {'exists': False}
        raise HTTPException(502, 'Could not read schedule') from exc
    return {'exists': True, 'paused': desc.schedule.state.paused}

@router.post('/{workflow_id}/schedule/{operation}')
async def pause(workflow_id: str, operation: str, tenant: str = Depends(require_tenant_id), session: Session = Depends(get_session)):
    _get_workflow(session, workflow_id, tenant)
    if operation not in {'pause', 'resume'}: raise HTTPException(404)
    handle = (await client()).get_schedule_handle(sid(tenant, workflow_id))
    try:
        if operation == 'pause': await handle.pause(note='Paused from console')
        else: await handle.unpause(note='Resumed from console')
    except RPCError as exc: raise HTTPException(409, 'Create a schedule first') from exc
    return {'exists': True, 'paused': operation == 'pause'}
