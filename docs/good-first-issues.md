# Good First Issues (Community Backlog)

1. **`[mcp]` Add PagerDuty / On-Call read-only MCP tool (`mcp/servers/pagerduty.py`)** — Expose `get_oncall_engineer` and `list_recent_incidents` for the `incident` network.
2. **`[mcp]` Add Sonarqube quality-gate MCP tool (`mcp/servers/sonarqube.py`)** — Allow the `verifier` agent to query code coverage & vulnerability status.
3. **`[mcp]` Add GitHub Dependabot alert reader to `mcp/servers/github.py`** — Support automated dependency upgrade triage inside `sdlc`.
4. **`[eval]` Add 5 multi-turn `sdlc` rollback failure eval cases (`evals/cases/sdlc.yaml`)** — Verify `verifier` halts release when migration tests fail.
5. **`[eval]` Add `cost-optimiser` Kubernetes idle-node rightsizing eval cases (`evals/cases/cost_optimiser.yaml`)**.
6. **`[eval]` Add indirect prompt-injection test fixtures inside Jira issue descriptions (`tests/redteam/test_prompt_injection.py`)**.
7. **`[network]` Add `compliance-audit.yaml` agent network (`networks/`)** — Read-only policy & drift auditor querying `cloud-control-plane` MCP.
8. **`[network]` Add `dependency-updater.yaml` agent network (`networks/`)** — Proposes Dependabot/CVE PRs behind `WALK` approval.
9. **`[safety]` Add webhook retry backoff and HMAC signature header to `safety/approvals.py`** — Authenticate Slack/Teams approval callbacks.
10. **`[backstage]` Surface live agent step stream inside `backstage/` entity panel spec**.
