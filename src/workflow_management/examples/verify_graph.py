"""Exercise an isolated local Temporal server, including schedule controls."""
import asyncio
from datetime import timedelta
from uuid import uuid4
from temporalio.client import Client, Schedule, ScheduleActionStartWorkflow, ScheduleSpec, ScheduleIntervalSpec, ScheduleState
from temporalio.worker import Worker
from workflow_management.temporal.graph import GraphWorkflow

async def main():
    client = await Client.connect('localhost:7234')
    graph = {'nodes':[{'id':'start','type':'manual_trigger'},{'id':'condition','type':'condition','config':{'operator':'AND','rules':[{'field':'late','value':True}]}},{'id':'yes','type':'end'},{'id':'no','type':'end'}], 'edges':[{'source':'start','target':'condition'},{'source':'condition','target':'yes','source_handle':'true'},{'source':'condition','target':'no','source_handle':'false'}]}
    queue = 'verify-'+str(uuid4())
    async with Worker(client, task_queue=queue, workflows=[GraphWorkflow]):
        for late, expected in [(True, 'yes'), (False, 'no')]:
            result = await client.execute_workflow(GraphWorkflow.run, {'definition':graph,'version':1,'input':{'late':late}}, id=str(uuid4()), task_queue=queue)
            assert result['steps'][-1]['node_id'] == expected
        assert len([item async for item in client.list_workflows(query=f'WorkflowType = "GraphWorkflow"', limit=10)]) >= 2
        sid = str(uuid4())
        handle = await client.create_schedule(sid, Schedule(action=ScheduleActionStartWorkflow(GraphWorkflow.run, {'definition':graph,'version':1,'input':{'late':True}}, id=str(uuid4()), task_queue=queue), spec=ScheduleSpec(intervals=[ScheduleIntervalSpec(every=timedelta(hours=1))]), state=ScheduleState(paused=True)))
        assert (await handle.describe()).schedule.state.paused
        await handle.unpause()
        assert not (await handle.describe()).schedule.state.paused
        await handle.pause()
        assert (await handle.describe()).schedule.state.paused
        await handle.delete()
    print('PASS: true/false graph execution, schedule creation, pause and resume')

if __name__ == '__main__': asyncio.run(main())
