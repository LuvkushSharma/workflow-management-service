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
| `active` | An immutable version that accepts normal runs. |
| `shadow` | Evaluated against selected triggers with side-effecting actions disabled or simulated. |
| `archived` | Retained for history; cannot receive new runs. |

Schedules have their own `enabled` or `paused` state and point to a specific published version. Existing runs remain pinned to the version with which they started.

## Current milestone

The repository has a FastAPI service scaffold and a small Temporal learning example: one Workflow, one Activity, a worker process, and a command that starts a run. Workflow CRUD, schedules, tenant authentication, and production visibility are later stages. See the [architecture and delivery plan](docs/architecture.md).

## Local development

Requires Python 3.12 or newer.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e '.[dev]'
cp .env.example .env
python -m uvicorn workflow_management.main:app --reload
```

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

The worker polls the `workflow-management` task queue. The sample Workflow asks Temporal to run the `greet` Activity, receives its result, and completes. This example is intentionally code-defined; the next feature milestone will add stored draft definitions and lifecycle APIs.

## Security direction

The workflow service is internal to the platform. The main backend will authenticate customers, then authenticate its service-to-service calls. Tenant identity must come from trusted authentication context. Provider and tool credentials must be stored as secret references, never in workflow JSON or execution logs. User-written code will not run inside the API or worker process; a sandbox is a later platform capability.

## Project guidance

- [Architecture and delivery plan](docs/architecture.md)
- [Repository contribution and agent guidance](AGENTS.md)
- [Workflow management skill](.agents/skills/workflow-management/SKILL.md)
