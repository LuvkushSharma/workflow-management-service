<div align="center">

# Workflow Management Service

**A durable workflow control plane for the Agent Platform.**

Create versioned workflows, manage schedules, and coordinate reliable execution with Temporal.

[Architecture](docs/architecture.md) · [API reference](http://127.0.0.1:8000/docs)

</div>

---

## What this service does

The Workflow Management Service is the platform's internal service for customer-created workflows. The main `agent-platform` backend authenticates customer requests and calls this service. The separate `agent-platform-console` gives customers a visual way to draft, publish, schedule, and inspect workflows.

This repository will contain the workflow API and Temporal worker code. They can run as separate processes: the API manages definitions and schedules, while workers perform workflow and activity code.

## How the pieces work

```mermaid
flowchart LR
    UI[Platform Console] -->|Customer request| API[Agent Platform API]
    API -->|Authenticated internal request| WM[Workflow Management API]
    WM -->|Save definitions and versions| DB[(Workflow database)]
    WM -->|Create or update schedules| TS[Temporal Service]
    TS -->|Workflow and activity tasks| W[Workflow workers]
    W -->|Run registered actions| ACTIONS[Models · APIs · memory · knowledge]
    TS -->|Durable run history| WM
    WM -->|Workflow status and timeline| API
    API --> UI
```

Think of Temporal as the durable dispatcher and notebook: it remembers what happened and when work should resume. Workers are the programs that poll Temporal task queues and perform registered workflow and activity code. Our service uses Temporal APIs to create schedules and start or inspect runs.

## Workflow lifecycle

Workflow version lifecycle and schedule lifecycle are separate:

| Workflow version | Meaning |
| --- | --- |
| `draft` | Editable and not available to normal triggers. |
| `active` | An immutable version used for new workflow runs. |
| `shadow` | Reserved for comparison runs; side-effecting actions must be disabled or simulated when execution is added. |
| `archived` | Retained for history; cannot receive new runs. |

Schedules have their own `enabled` or `paused` state and point to a specific published version. Existing runs remain pinned to the version with which they started.

## Current milestone

The service has tenant-scoped internal endpoints to create and list workflows, read a workflow, save a new draft version, edit a draft, and transition versions among draft, active, shadow, and archived states. It also has a small code-defined Temporal example with one Workflow, one Activity, a worker process, and a command that starts a run. Temporal-backed customer workflow execution and schedules are later stages. See the [architecture and delivery plan](docs/architecture.md).

## Local development

Requires Python 3.12 or newer.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e '.[dev]'
cp -n .env.example .env
alembic upgrade head
python -m uvicorn workflow_management.main:app --reload
```

Set `WORKFLOW_SERVICE_TOKEN` in `.env` to a private local value before calling `/internal/v1/workflows`. Calls also require `X-Tenant-ID`; in the platform, the main backend supplies that value from authenticated tenant context. Do not expose this internal service directly to browsers. This shared token is a local integration boundary; production service identity and token rotation are future work.

An `agent` node runs an active Agent Platform profile from a Temporal activity. Set the workflow service's `WORKFLOW_SERVICE_TOKEN` to the same value as the platform API's `WORKFLOW_MANAGEMENT_SERVICE_TOKEN`, and set `AGENT_PLATFORM_BASE_URL` to the platform API URL. The activity sends the tenant ID from the workflow execution; the platform validates the service token and agent tenant before running it. An `llm` node uses the platform's workspace-default model credentials. An `http` node sends workflow data to an HTTPS endpoint, with an optional auth secret referenced by an environment variable on the worker. A `custom_code` node executes a Python or Node handler in a local child process with a timeout and output cap. Treat custom code as trusted local developer code; this child process is not a hardened security sandbox.

The workflow endpoints are listed in the generated OpenAPI page. They require `Authorization: Bearer <workflow-service-token>` and `X-Tenant-ID: <trusted-tenant-id>`. Draft graph data uses `schema_version`, `nodes`, and `edges`; editor canvas state is saved separately from the execution graph. Active graph versions run through the Temporal worker; drafts are validated and saved without execution.

| Method | Route | Purpose |
| --- | --- | --- |
| `POST` | `/internal/v1/workflows` | Create a workflow and its first draft. |
| `GET` | `/internal/v1/workflows` | List this tenant's workflows. |
| `GET` | `/internal/v1/workflows/{workflow_id}` | Read a workflow and its versions. |
| `POST` | `/internal/v1/workflows/{workflow_id}/versions` | Create the next draft version. |
| `PUT` | `/internal/v1/workflows/{workflow_id}/versions/{version_number}` | Edit a draft's graph and editor state. |
| `POST` | `/internal/v1/workflows/{workflow_id}/versions/{version_number}/transitions` | Move a version to active, shadow, or archived. |

Run the service tests with `python -m pytest`. They use an isolated in-memory SQLite database and test-only service authentication.

Open [the API documentation](http://127.0.0.1:8000/docs), [health](http://127.0.0.1:8000/health), or [readiness](http://127.0.0.1:8000/ready). Health endpoints currently report that this process is available; dependency checks will be added when the database and Temporal client are implemented.

### Run the Temporal learning example

Install the Temporal CLI once with Homebrew, then leave its local development service running in one terminal:

```bash
brew install temporal
mkdir -p .local
temporal server start-dev --db-filename .local/temporal.db
```

The local Temporal UI is at [http://localhost:8233](http://localhost:8233). In another terminal, from this repository with the virtual environment active, start the worker:

```bash
python -m workflow_management.worker
```

In a third terminal, start the sample Workflow:

```bash
python -m workflow_management.examples.run_greeting
```

The worker polls the `workflow-management` task queue. It also registers the graph workflow activities for agent, model, HTTP, and custom-code steps. Keep the API and worker running alongside Temporal when launching the platform console.

## Security direction

The graph runtime supports manual triggers, transforms, conditions, end nodes, child workflows, agent runs, workspace model calls, HTTPS requests, and Python or Node code. A child-workflow node names another workflow ID; run submission resolves that workflow within the same tenant, requires an active version, and pins that version into the parent run. Temporal starts it as a child execution and returns its output to the parent step. Cyclic child-workflow references are rejected. HTTP requests reject redirects and private DNS targets; secrets are referenced by worker environment variable name.

The workflow service is internal to the platform. Tenant identity must come from trusted authentication context. Provider and tool credentials must be stored as secret references, never in workflow JSON or execution logs. Custom code runs in a time-bounded child process on the local worker, but that process is not a hardened sandbox. Only run code written by developers you trust, and do not expose this local worker to untrusted workflow authors.

## Project guidance

- [Architecture and delivery plan](docs/architecture.md)
- [Repository contribution and agent guidance](AGENTS.md)
- [Workflow management skill](.agents/skills/workflow-management/SKILL.md)
