"""Start the sample Temporal workflow and print its result."""

import asyncio
from uuid import uuid4

from temporalio.client import Client

from workflow_management.config import settings
from workflow_management.temporal.workflows import GreetingWorkflow


async def run() -> None:
    client = await Client.connect(
        settings.temporal_address,
        namespace=settings.temporal_namespace,
    )
    result = await client.execute_workflow(
        GreetingWorkflow.run,
        "Temporal learner",
        id=f"greeting-{uuid4().hex}",
        task_queue=settings.temporal_task_queue,
    )
    print(result)


def main() -> None:
    asyncio.run(run())


if __name__ == "__main__":
    main()

