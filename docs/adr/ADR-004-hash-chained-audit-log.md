# ADR-004: Persist Events in a SHA-256 Hash-Chained Audit Log

- **Status:** Accepted
- **Date:** 2026-12-21

## Context
Security and compliance auditors require verifiable proof that recorded prompts, tool calls, policy verdicts, and human approvals were neither reordered nor altered after execution.

## Decision
Implement an append-only SHA-256 hash chain in PostgreSQL/SQLite (`safety/audit_log.py`) where each row computes `entry_hash = SHA256(prev_hash || canonical_payload || timestamp)`, paired with PII/secret stripping via `PrivateDataChannel` so raw secrets never enter logs.

## Consequences
Any post-hoc row mutation, deletion, or payload tampering is immediately detected by `verify_chain()`.
