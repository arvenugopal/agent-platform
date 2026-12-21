# ADR-002: Author Agent Networks in Schema-Validated YAML

- **Status:** Accepted
- **Date:** 2026-12-21

## Context
Domain experts (reliability engineers, release leads, FinOps analysts) need to compose multi-agent workflows without modifying Python orchestrator internals or accidentally opening unsafe agent-to-agent delegation paths.

## Decision
Define agent networks declaratively in `networks/*.yaml` and enforce strict Pydantic validation on load (`core/network_loader.py`) covering unique agent names, allowed downstream references, tool allow-lists, risk tiers (`low | medium | critical`), step caps, and token budgets.

## Consequences
Invalid network references, cyclic unbounded edges, or undeclared tools fail fast at load time and in CI before deployment.
