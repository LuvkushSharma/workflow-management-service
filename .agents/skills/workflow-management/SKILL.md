---
name: workflow-management
description: "Work on the workflow-management-service repository: shape workflow definitions and lifecycle, integrate Temporal schedules and workers, or explain workflow execution and visibility."
---

# Workflow Management Service

Read [the architecture](../../../docs/architecture.md), [README](../../../README.md), and [AGENTS.md](../../../AGENTS.md) before changing service boundaries, workflow lifecycle, or Temporal integration.

## Project boundaries

- This is the internal workflow service. The main `agent-platform` backend is the public customer API; the `agent-platform-console` is a separate UI.
- Keep workflow control API and Temporal worker code in this repo, with independently runnable process entry points.
- Temporal owns durable run history, timers, and task dispatch. Our API uses the Temporal Client; our workers register code and poll queues.
- Keep customer workflow definitions as validated, versioned platform data. A run pins its immutable version.
- Keep version lifecycle (`draft`, `active`, `shadow`, `archived`) separate from schedule state (`enabled`, `paused`). Shadow runs must not perform side effects.
- Temporal workflow code must be deterministic. Put database calls, model calls, network calls, and other side effects in registered Activities. Add idempotency when an Activity can repeat a side effect.
- Do not execute arbitrary customer code in the API or ordinary workers. Design a separate sandbox before supporting it.
- Use tenant identity supplied by trusted authentication context. Keep tenant filters on reads, writes, schedules, and run lookups.
- Keep secret values out of workflow JSON, Temporal arguments, logs, and traces. Use references and redaction.

## Teaching and change habits

- The project owner is learning Temporal and agent engineering from the beginning. Explain new terms in plain words and connect each design choice to the end-to-end flow.
- Keep the first implementation small, but record lasting architecture decisions in `docs/architecture.md`.
- Verify current Temporal SDK behavior against official documentation when changing integration code.
- Follow `AGENTS.md` for package boundaries, migrations, and milestone commits.
