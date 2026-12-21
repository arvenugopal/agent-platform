# ADR-003: Enforce Agent Action Boundaries with OPA

- **Status:** Accepted
- **Date:** 2026-12-21

## Context
Hardcoding authorization checks inside prompt instructions or agent Python handlers cannot withstand prompt injection attacks and leaves teams unable to dial autonomy (`CRAWL`, `WALK`, `RUN`) independently per component.

## Decision
Route every proposed tool execution and environment transition through **Open Policy Agent (OPA)** Rego rules (`safety/policies/agent_actions.rego` + `safety/opa_engine.py`), combining tool `risk_tier`, kill switch status, target environment, and component autonomy fetched from `ai-dev-portal`.

## Consequences
Even if a model hallucinates or receives indirect prompt injection, critical/production mutations are deterministically denied or paused for human approval.
