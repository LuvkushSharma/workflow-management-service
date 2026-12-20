"""Code-defined Temporal workflows for learning and service execution."""

from datetime import timedelta

from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from workflow_management.temporal.activities import greet


@workflow.defn(name="GreetingWorkflow")
class GreetingWorkflow:
    """Run a single activity and return its result."""

    @workflow.run
    async def run(self, name: str) -> str:
        return await workflow.execute_activity(
            greet,
            name,
            start_to_close_timeout=timedelta(seconds=10),
        )

