# Security Policy

## Scope
`agent-platform` is an open-source enterprise reference build using synthetic data only.

## Reporting a Vulnerability
Do not open public GitHub issues for suspected vulnerabilities in prompt guards, OPA policies, sandbox isolation, or audit hashing. Contact maintainers privately via GitHub Security Advisories with reproduction steps and affected file paths.

## Mandatory Pre-Merge Security Controls
- Prompt injection & PII/secret leakage suites (`tests/redteam/`) must report **0 failures**.
- OPA policy unit tests (`tests/unit/test_opa_and_safety.py`) must pass.
- No secrets or live customer credentials may appear in commits or YAML fixtures.
