# Northstar Workflow Management Service — Durable Temporal Workflows

![Northstar workflow service: versioned definitions, graph validation, Temporal, and activity workers](docs/assets/architecture-overview.svg)

**Workflow Management Service** is Northstar's internal workflow orchestration API and Temporal worker for durable AI workflow automation. It stores tenant-scoped workflow definitions and immutable active versions, validates executable graphs, starts scheduled and on-demand runs, and records results for inspection.

This service is designed to sit behind the authenticated [Agent Platform API](https://github.com/LuvkushSharma/agent-platform); the browser does not call it directly. Temporal owns durable run state, timers, retries, and execution history, while registered workers perform workflow activities.

[Agent Platform API](https://github.com/LuvkushSharma/agent-platform) · [Console workflow builder](https://github.com/LuvkushSharma/agent-platform-console) · [Complete local setup](https://github.com/LuvkushSharma/agent-platform#local-setup)

## What it does

- Create and validate tenant-scoped workflow definitions and draft versions.
- Activate, shadow, and archive workflow versions while keeping active versions immutable.
- Execute manual and scheduled runs with Temporal durability and retries.
- Run transforms, conditions, child workflows, agent calls, model calls, and configured HTTPS actions.
- Return run status, workflow version identity, and step input/output to the platform API.

## Architecture

```mermaid
flowchart LR
  Browser[Console] --> Platform[Agent Platform API]
  Platform -->|Service token + trusted tenant| API[Workflow Management API :8000]
  API --> DB[(Workflow metadata database)]
  API -->|Start, inspect, schedule| Temporal[Temporal :7233]
  Worker[Workflow worker] -->|Poll task queue| Temporal
  Worker -->|Agent/model activity| Platform
  Worker -->|Configured HTTPS action| External[External API]
  TemporalUI[Temporal UI :8233] --- Temporal
```

The API owns tenant-scoped versions and execution orchestration. Temporal owns durable execution state, timers and event history. The worker performs registered activities. The Agent Platform API validates agent profiles and provider credentials before workflow activities access them.

## Supported workflow graph

- Manual trigger, field transform, AND/OR condition and finish.
- Child workflow: starts a same-tenant active workflow as a Temporal child and returns its output. The run pins the active child version; cyclic references are rejected.
- Agent: calls a selected active tenant agent through the platform's internal service route.
- AI model: calls the workspace-default model through the platform, keeping provider credentials server-side.
- HTTP request: sends current graph data to an HTTPS endpoint, or query parameters for GET. It can read an auth token from a worker environment variable, disables redirects and rejects private network targets.
- Python/Node code: invokes a handler in a local child process with a time and output limit. This is not a hardened sandbox; only trusted local developers should author or activate these steps.

The console saves editor coordinates separately from the executable `nodes` and `edges`. Draft versions can be edited; active versions are immutable. Each run stores its workflow/version identity and step input/output so the console can show a trace.

## Local setup

Requires Python 3.12 or newer, a running Temporal development server, and the Agent Platform API. Qdrant and model providers are needed only by actions that use Knowledge or AI.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e '.[dev]'
cp -n .env.example .env
```

Set a private random `WORKFLOW_SERVICE_TOKEN` of at least 32 characters. Set the same value as `WORKFLOW_MANAGEMENT_SERVICE_TOKEN` in `agent-platform/.env`; set `AGENT_PLATFORM_BASE_URL=http://127.0.0.1:8001` here. Every workflow and execution route requires this internal bearer token and a validated `X-Tenant-ID`; only `/health` and `/ready` are public probes. The API is intended to stay private behind Agent Platform.

For HTTP action credentials, put the secret in the workflow worker's environment and explicitly list its variable name in `WORKFLOW_HTTP_SECRET_ENV_ALLOWLIST`. Workflow definitions can store the variable reference and a standard header prefix such as `Bearer `, but never the secret value itself. Use HTTPS for external endpoints. Apply migrations and run the API:

```bash
python -m alembic upgrade head
python -m uvicorn workflow_management.main:app --reload --port 8000
```

In another terminal, activate the same environment and start the Temporal worker:

```bash
python -m workflow_management.worker
```

Start local Temporal with the Temporal CLI if it is not running already:

```bash
mkdir -p .local
temporal server start-dev --db-filename .local/temporal.db
```

The local Temporal UI is at [http://localhost:8233](http://localhost:8233). Keep the API, worker and Temporal server running while you run workflows. Restart the worker when its registered activities change.

## Service boundary

Internal workflow endpoints require `Authorization: Bearer <workflow-service-token>` and `X-Tenant-ID: <trusted-tenant-id>`. In Northstar, only Agent Platform sends these headers; it derives tenant identity from the signed user session. Do not expose the internal service token to browsers or logs.

The API facade is documented by the generated OpenAPI page at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs). Main operations include:

| Method | Route | Purpose |
| --- | --- | --- |
| `POST` | `/internal/v1/workflows` | Create a workflow and its first draft version |
| `GET` | `/internal/v1/workflows` | List the tenant's workflows |
| `GET` | `/internal/v1/workflows/{workflow_id}` | Read workflow versions |
| `POST` | `/internal/v1/workflows/{workflow_id}/versions` | Create a new draft version |
| `PUT` | `/internal/v1/workflows/{workflow_id}/versions/{version_number}` | Save edits to a draft |
| `POST` | `/internal/v1/workflows/{workflow_id}/versions/{version_number}/transitions` | Activate, shadow or archive a version |
| `POST` | `/internal/v1/workflows/{workflow_id}/runs` | Start an active version in Temporal |
| `GET` | `/internal/v1/workflows/{workflow_id}/runs` | List run summaries |
| `GET` | `/internal/v1/workflows/{workflow_id}/runs/{run_id}` | Read run state and result |

## Checks

```bash
.venv/bin/python -m pytest -q
```

## Render persistence

Set `APP_ENV=production` and `WORKFLOW_STORAGE_PROVIDER=mongodb` on the Render API service. Set `MONGO_DB_URI_TEMPLATE` to the Atlas host URI (for example `mongodb+srv://<username>:<password>@cluster.example.net/`), then set `MONGO_DB_USER_NAME`, `MONGO_DB_USER_PASSWORD`, and `MONGO_DB_NAME=workflow_management`. The service pings Atlas during startup and stores each tenant-owned workflow with its version history in the `workflows` collection. Keep the Mongo credentials and `WORKFLOW_SERVICE_TOKEN` in Render's secret environment settings. Configure Atlas Network Access to allow the Render service to connect.

Run the API as a private Render service with `uvicorn workflow_management.main:app --host 0.0.0.0 --port $PORT`, and run `python -m workflow_management.worker` as a separate Background Worker. Give both services the same Mongo, Temporal, and workflow token settings. For Temporal Cloud, set `TEMPORAL_ADDRESS` to the namespace endpoint (including port 7233), `TEMPORAL_NAMESPACE` to the full namespace, and `TEMPORAL_API_KEY` to a private API key. The shared client enables TLS when an API key is present. Local Temporal continues to use `TEMPORAL_ADDRESS=localhost:7233` with no API key.
