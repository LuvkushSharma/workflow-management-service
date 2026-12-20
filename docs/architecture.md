# Architecture and delivery plan

## Purpose

Workflow Management Service owns the lifecycle and execution integration for workflows created on the Agent Platform. The main platform backend remains the public customer API. It authenticates customers and calls this internal service. The console calls the main backend, not Temporal directly.

This service repository contains both the workflow control API and Temporal application code. The API and worker processes can be deployed separately from the same codebase. Temporal Service is a separate dependency, managed or run locally for development.

## System context

```mermaid
flowchart TB
    Customer[Customer] --> Console[Agent Platform Console]
    Console -->|Public API| Platform[Main Agent Platform Backend]
    Platform -->|Authenticated internal API| Control[Workflow Management API]
    Control --> DB[(Workflow definitions and schedule metadata)]
    Control -->|Temporal Client| Temporal[Temporal Service]
    Temporal -->|Poll task queues| Workers[Temporal Workers]
    Workers --> Activities[Registered activities]
    Activities --> Integrations[Models · tool gateway · memory · knowledge]
    Temporal --> History[Durable execution history]
    Control -->|Correlated run view| Platform
    History -->|Execution identifiers and status| Control
```

## Responsibilities

### Main Agent Platform backend

- Owns the external customer-facing authentication boundary.
- Derives tenant and caller identity from trusted credentials.
- Validates product-level permissions before calling an internal service.
- Presents one stable external API to the console and future SDKs.

### Workflow Management Service

- Stores workflow definitions and immutable versions.
- Validates graph structure and node configuration before publishing.
- Manages version lifecycle and schedule state.
- Uses the Temporal Client to create, update, pause, trigger, and inspect schedules and executions.
- Provides a normalized workflow-run timeline correlated with Temporal execution IDs and Langfuse trace IDs.
- Hosts separate API and worker entry points. Workers register workflow types and activity implementations, then poll task queues.

### Temporal Service

- Stores durable workflow execution history and timers.
- Dispatches workflow and activity tasks to workers through task queues.
- Starts workflow executions for schedules.
- Does not execute our customer-specific HTTP, email, LLM, or memory code; our registered worker activities do that.

Temporal Workflows must be deterministic so that replay rebuilds the same state. External API requests, model calls, and database operations belong in Activities. Activity retries can repeat external effects, so activities that mutate outside systems need idempotency protection.

## Definitions and lifecycle

### Workflow definition

A workflow definition is a platform-owned, versioned graph specification. The visual editor may use React Flow, but its node positions and canvas state are editor details. The service validates and persists a stable execution schema that the backend and workers understand.

An execution refers to one immutable workflow version. Publishing a new version does not alter in-flight executions.

### Workflow version lifecycle

| State | Meaning |
| --- | --- |
| `draft` | Editable; cannot receive normal triggers. |
| `active` | Published immutable version intended to receive normal triggers. Graph execution is not connected yet. |
| `shadow` | Reserved for selected comparison inputs; when execution is added, side-effecting actions must be simulated or blocked. |
| `archived` | Kept for history and inspection; cannot receive new triggers. |

The exact rules for having one active version and optional shadow versions per workflow/environment will be enforced by service-level lifecycle operations, not by UI conventions.

### Schedule lifecycle

Schedules are separate resources that point to a published workflow version and include a trigger interval/calendar, timezone, and overlap policy. A schedule may be `enabled` or `paused`. Pausing a schedule prevents future starts; it does not implicitly pause an already-running workflow.

Temporal schedules are the durable trigger mechanism. The SQL database stores product-facing configuration and a Temporal schedule identifier. Create/update operations must be idempotent and recoverable if the database or Temporal call fails midway; this integration needs an explicit reconciliation design before production use.

## Workflow execution model

1. A customer edits a draft through the console; the console calls the platform backend.
2. The platform backend authenticates the customer and calls this service with trusted tenant context.
3. The workflow service validates and stores the graph and version.
4. Publishing validates allowed node types, graph connections, input/output schemas, and policy constraints.
5. The workflow service's Temporal Client starts an execution or creates/updates a Temporal Schedule.
6. Temporal stores the execution history and adds tasks to the correct task queue.
7. A worker polls the queue, replays deterministic workflow code, and requests Activities for side effects.
8. Registered activities call models, the tool gateway, memory, knowledge, or external APIs.
9. The service correlates Temporal events with Langfuse traces and presents an understandable run timeline.

## Activity catalogue

Customers select supported action types from a catalogue; each action type is registered in worker code. Initial candidates are HTTP request, condition/filter, LLM classification, agent invocation, memory search, knowledge search, wait for event, and child workflow. Email and attachment handling follow after credentials, identity, idempotency, and input/output schemas are designed.

The first custom-code experience should use a restricted expression/filter language. Arbitrary customer code must run in a separately designed sandbox, not in the API or standard workflow worker process.

## Data and security boundaries

- Tenant identity comes from authenticated platform context; clients cannot select another tenant by editing graph payloads.
- Definitions, schedules, run metadata, and logs are tenant-scoped.
- Provider and integration credentials are secret references; secret values never live in graph JSON, Temporal arguments, or ordinary logs.
- Temporal history persists Workflow inputs and Activity results. Sensitive values require redaction or token-reference design before they are passed to Temporal.
- Shadow mode simulates or blocks actions with side effects, such as sending email, writing records, or invoking mutating APIs.
- Workflow definitions are size-limited and schema-validated before saving or starting.
- Execution visibility is built from Temporal's durable state plus Langfuse spans. Neither source alone is the full customer-facing explanation.

## Observability and explainability

Temporal provides durable execution state and event history. Langfuse records model and application observations. The platform correlates them with stable workflow, version, run, activity, tenant, and trace IDs. Access to raw model inputs and outputs is configurable, sensitive values are redacted, and retention is documented. Customer-facing timelines use safe summaries and step status rather than requiring customers to interpret SDK internals.

## Delivery stages

1. **Repository foundation and Temporal learning slice:** service instructions, package layout, API health routes, architecture decisions, plus a code-defined Workflow, Activity, Temporal Client, and worker polling a task queue.
2. **Workflow definition API:** tenant-scoped draft creation, schema validation, versioning, and draft/active/shadow/archive transitions. Initial create/list/read/edit/version routes are implemented; stable execution catalogue validation and cross-service identity remain future work.
3. **Temporal control API:** start runs for stored workflow versions, connect schedules to the Temporal Client and worker runtime, and reconcile persistence with Temporal operations.
4. **Graph execution contract:** validate a generic versioned workflow graph, then interpret supported node types through deterministic workflow code and registered activities.
5. **Agent and memory actions:** invoke the Agent Platform agent harness and the existing Agentic Memory API as explicit action types.
6. **Reliable integrations:** HTTP, wait-for-event, child workflows, idempotency, retry policy, human approval, and email actions.
7. **Explainability and evaluations:** correlated Temporal/Langfuse view, routing/agent evaluations, and failure tests.
8. **Visual editor integration:** connect the separate console to the stable API and show draft, active, shadow, paused schedule, and run states.
9. **Deployment and scale:** choose Temporal hosting, database, worker placement, secrets, tenant controls, and backup/restore after the local behavior is understood.

## First implementation milestone

The service exposes process-level `GET /health` and `GET /ready` routes and a tenant-scoped internal workflow-definition API. SQLite/PostgreSQL schema and migrations store workflows and versions. A code-defined Temporal example exercises a Workflow, Activity, worker, and client. Database readiness checks, Temporal-backed customer graph execution, schedule APIs, and production service authentication are not implemented yet.

