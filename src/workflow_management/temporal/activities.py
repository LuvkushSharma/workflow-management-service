"""Registered activity implementations used by Temporal workers."""

from temporalio import activity


@activity.defn(name="greet")
async def greet(name: str) -> str:
    """Return a greeting; this activity is the first worker exercise."""
    return f"Hello, {name}!"

