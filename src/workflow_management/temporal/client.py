"""Shared Temporal client connection for the API and worker processes."""

from temporalio.client import Client

from workflow_management.config import settings


async def connect_temporal() -> Client:
    """Connect locally without auth or to Temporal Cloud with API-key TLS."""
    api_key = settings.temporal_api_key.get_secret_value().strip()
    return await Client.connect(
        settings.temporal_address,
        namespace=settings.temporal_namespace,
        api_key=api_key or None,
        tls=True if api_key else None,
    )
