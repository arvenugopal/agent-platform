# ADR-001: Orchestrate Multi-Agent Workflows on LangGraph

- **Status:** Accepted
- **Date:** 2026-12-21

## Context
Enterprise SDLC, incident diagnosis, and cost optimization workflows require stateful agent routing, parallel verification branches, bounded repair iterations, human-in-the-loop interrupts before critical mutations, and durable checkpoints across pod restarts.

## Decision
Adopt **LangGraph** state-graph semantics in `core/orchestrator.py` backed by Postgres (and SQLite for offline tests/CI), providing explicit typed `RunState`, conditional edges per YAML `allowed_downstream_agents`, parallel fan-out/fan-in stages, interrupt/resume hooks for human approvals, and deterministic max-step guards.

## Consequences
All workflow transitions become inspectable state transitions captured in the SHA-256 audit chain and OpenTelemetry traces.
