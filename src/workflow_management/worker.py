"""Temporal worker process entry point."""

import asyncio
import logging

from temporalio.client import Client
from temporalio.worker import Worker

from workflow_management.config import settings
from workflow_management.temporal.activities import greet, http_request, run_agent, run_custom_code, run_llm
from workflow_management.temporal.workflows import GreetingWorkflow
from workflow_management.temporal.graph import GraphWorkflow


async def run_worker() -> None:
    """Connect to Temporal and poll the configured task queue."""
    client = await Client.connect(
        settings.temporal_address,
        namespace=settings.temporal_namespace,
    )
    worker = Worker(
        client,
        task_queue=settings.temporal_task_queue,
        workflows=[GreetingWorkflow, GraphWorkflow],
        activities=[greet, run_agent, run_llm, http_request, run_custom_code],
    )
    logging.getLogger(__name__).info(
        "Temporal worker polling task queue %s at %s",
        settings.temporal_task_queue,
        settings.temporal_address,
    )
    await worker.run()


def main() -> None:
    logging.basicConfig(level=settings.log_level.upper())
    try:
        asyncio.run(run_worker())
    except KeyboardInterrupt:
        logging.getLogger(__name__).info("Temporal worker stopped")


if __name__ == "__main__":
    main()

