# Repository guidance

- This repo owns workflow definitions, versions, lifecycle, schedules, Temporal integration, and workflow worker implementations.
- The public customer-facing entry point is the separate `agent-platform` backend. Keep this service's API internal and tenant-aware.
- `agent-platform-console` is a separate UI. Persist a platform-owned, versioned workflow definition rather than using canvas drawing data as the execution contract.
- Temporal owns durable execution history, timers, and task dispatch. Our workers register workflow/activity code and poll Temporal task queues; do not build a competing queue or worker manager.
- Keep Temporal workflow code deterministic. Put LLM calls, external API calls, database access, and other side effects in activities.
- Activities may retry. Design external side effects with idempotency keys or equivalent duplicate protection.
- Keep workflow version lifecycle separate from schedule enabled/paused state. A run pins the immutable version it started with.
- Shadow runs must not perform real side effects. Use simulation or explicitly approved read-only actions.
- Never run arbitrary customer code in the API or regular Temporal worker process. Treat isolated code execution as a separate future runtime.
- Keep credentials out of workflow definitions, logs, and traces. Use secret references and redact sensitive inputs and outputs.
- Explain new platform concepts in plain language; the owner is learning agents and Temporal from the beginning.
- Research current official documentation before changing Temporal SDK usage or deployment guidance.
- At completed milestones, review the diff, run the requested checks, commit with a Conventional Commit message, and push to `main`.

## Python project

- Keep application code under `src/workflow_management/`.
- Keep HTTP routes thin; put lifecycle rules and Temporal coordination in service modules.
- Add database schema changes through Alembic migrations once persistence is introduced.
- Keep customer-visible workflow data tenant-scoped at every query and execution boundary.

