# Implementation Plan — `agent-platform`

Complete architecture, repository layout, component contracts, and milestone schedule for **`agent-platform`**, an open-source multi-agent enterprise platform running on EKS, AKS, and GKE.

---

## 1. Repository Layout

```text
agent-platform/
├── .github/
│   ├── ISSUE_TEMPLATE/good-first-issue.md
│   └── workflows/ci.yml                 # Ruff, Mypy, Pytest, MCP contracts, Red-team, Evals gate, Helm, Terraform/Checkov
├── LICENSE                              # Apache 2.0
├── CONTRIBUTING.md
├── CODE_OF_CONDUCT.md
├── SECURITY.md
├── README.md                            # Product Statement, Objective, Quick Start, Architecture & Cloud Comparison
├── pyproject.toml                       # Python tooling config (ruff, mypy, pytest, bandit)
├── requirements.txt
├── core/
│   ├── models.py                        # Pydantic schemas for networks, agents, run state, tool calls, verdicts
│   ├── network_loader.py                # YAML schema validator enforcing cycles/tools/downstream allow-lists
│   ├── orchestrator.py                  # LangGraph-compatible stateful runner (interrupts, parallel edges, checkpointing)
│   └── sandbox.py                       # Sandboxed runner interface (local subprocess / Kubernetes gVisor/Kata pod spec)
├── networks/
│   ├── sdlc.yaml                        # Front -> Intent -> Architecture -> Coding -> QA -> Verifier -> Release -> SRE (+ feedback)
│   ├── incident.yaml                    # Triage -> Parallel(logs, changes) -> Diagnosis -> Approval-gated Runbook
│   └── cost-optimiser.yaml              # Cost read (cloud-control-plane MCP) -> Rightsizing -> Approval PR
├── tools/
│   ├── registry.py                      # Deterministic tool dispatcher & schema validation
│   └── code_tools.py                    # Built-in lint, diff, and test execution helpers
├── mcp/
│   ├── base.py                          # Shared FastAPI/JSON-RPC MCP server factory (listTools, callTool)
│   └── servers/                         # github, jira, kubernetes, aws, azure, gcp, observability, cloud_control_plane
├── gateway/
│   ├── litellm_config.yaml              # Per-agent aliases, fallback chains, budget limits (Bedrock, Anthropic, OpenAI, Ollama)
│   └── client.py                        # Gateway client supporting live LiteLLM, local Ollama, and deterministic offline mock
├── safety/
│   ├── policies/agent_actions.rego      # Declarative OPA Rego policy evaluating risk_tier + autonomy_mode + kill switch
│   ├── opa_engine.py                    # OPA policy evaluator + ai-dev-portal autonomy API integration + offline fallback
│   ├── privacy.py                       # PrivateDataChannel stripping PII & secrets from prompts
│   ├── approvals.py                     # Approval store, webhook notifier (Slack/Teams), and resume handlers
│   ├── kill_switch.py                   # Per-run and global kill switch state
│   ├── budgets.py                       # Per-agent and per-run token/cost tracking
│   └── audit_log.py                     # Append-only SHA-256 hash-chained audit trail + chain verifier
├── api/
│   ├── storage.py                       # Dual SQLite (`:memory:`/file) and Postgres persistence for checkpoints, approvals & audit
│   ├── telemetry.py                     # OpenTelemetry traces & Langfuse exporter configuration
│   └── app.py                           # FastAPI API: /api/v1/runs, SSE event stream, approvals, kill-switch, audit, MCP endpoint
├── ui/
│   └── index.html                       # Lightweight web UI to watch runs, inspect audit chain & approve/reject interrupts
├── evals/
│   ├── thresholds.yaml                  # Release gate thresholds per network (min pass rate & max red-team failures = 0)
│   ├── cases/                           # Data-driven eval datasets for sdlc, incident, cost-optimiser
│   └── runner.py                        # Eval harness scoring completions, tool selection, safety & writing JSON/HTML reports
├── deploy/helm/agent-platform/          # Cross-cloud Helm chart + values-{aws,azure,gcp}.yaml + gVisor sandbox pod template
├── infra/
│   ├── modules/common/                  # Shared tagging/naming contract
│   ├── aws/                             # VPC, private EKS + sandbox pool, RDS PG, ElastiCache Redis, S3, ECR, KMS, Pod Identity
│   ├── azure/                           # VNet, private AKS + sandbox pool, Azure PG, Redis, Blob, ACR, Key Vault, Workload ID
│   └── gcp/                             # VPC, private GKE + gVisor sandbox pool, Cloud SQL PG, Memorystore, GCS, AR, KMS, WI
├── pipelines/
│   ├── aws/                             # buildspec + Terraform CodePipeline V2 (eval gate against Ollama, Trivy, cosign, EKS Helm)
│   ├── azure/                           # azure-pipelines.yml (eval gate, ACR, AKS Helm, Environments, WIF)
│   └── gcp/                             # cloudbuild.yaml + clouddeploy.yaml + skaffold.yaml (eval gate, AR, GKE requireApproval)
├── backstage/                           # System, Components, Resources, APIs, plugin metadata, Scaffolder templates & TechDocs
├── demo/                                # kind cluster config + Ollama docker-compose + sample repo/incidents + run_demo.sh
├── docs/
│   ├── ARCHITECTURE.md
│   ├── threat-model.md
│   ├── runbooks/                        # Network authoring, Incident response, Key & kill-switch operations
│   ├── good-first-issues.md
│   └── adr/                             # ADR-001..004
└── tests/
    ├── unit/                            # Orchestrator, YAML loader, OPA, privacy, kill switch, audit hash chain
    ├── mcp/                             # MCP JSON-RPC contract tests across all 8 servers + network MCP endpoint
    ├── evals/                           # Thresholds & eval runner CI gates
    └── redteam/                         # Prompt injection, indirect injection, tool misuse & leakage tests
```

---

## 2. Milestones & Verification Gates

| Milestone | Scope | Verification |
|---|---|---|
| **M1 — Foundation, Docs, Threat Model, ADRs & Schemas** | Repo governance (`LICENSE`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, 10 issues spec), `ADR-001..004`, Runbooks, `core/models.py`, `core/network_loader.py`, all 3 YAML networks (`sdlc`, `incident`, `cost-optimiser`), attribution checks. | `pytest tests/unit/test_m1_network_schema.py`, `ruff`, `mypy`. |
| **M2 — Safety Engine, Gateway & Core Orchestrator** | `safety/` (OPA Rego + evaluator, PrivateDataChannel, approvals + webhook mock, kill switch, token/USD budgets, SHA-256 hash-chained audit log), `gateway/` (LiteLLM config + Ollama/mock adapter), `core/orchestrator.py` (LangGraph-compatible state machine, interrupts, bounded loops, parallel branches), `core/sandbox.py`. | `pytest tests/unit/test_opa_and_safety.py tests/unit/test_audit_and_privacy.py tests/unit/test_budgets_and_killswitch.py tests/unit/test_orchestrator.py`. |
| **M3 — 8 MCP Servers, FastAPI Service, Web UI & Backstage Entities** | All 8 MCP servers (`github`, `jira`, `kubernetes`, `aws`, `azure`, `gcp`, `observability`, `cloud_control_plane`), FastAPI app (`api/app.py` with run/stream/approvals/kill-switch/audit + exposed MCP server per network), `ui/` web console, `backstage/` catalog/templates/TechDocs. | MCP contract tests (`tests/mcp/`) across all 8 servers + FastAPI integration tests. |
| **M4 — Eval Harness, Red-Team Suite & Evals CI Gate** | `evals/thresholds.yaml`, datasets across `sdlc`, `incident`, and `cost-optimiser`, `evals/runner.py`, red-team prompt injection & exfiltration tests (`tests/redteam/`). | `pytest tests/evals tests/redteam` + CLI eval gate enforcing zero critical failures and threshold pass rates. |
| **M5 — Cross-Cloud Helm Chart, Terraform (`AWS`/`Azure`/`GCP`), Native CI/CD & Kind/Ollama Demo** | `deploy/helm/agent-platform/` (`values-{aws,azure,gcp}.yaml`), `infra/{aws,azure,gcp}` (with private K8s + locked-down gVisor/Kata sandbox pool, managed PG/Redis/object storage/registry/ESO/WI), `pipelines/{aws,azure,gcp}/` enforcing eval gate, `demo/` (`docker-compose.yml` + `kind-config.yaml` + `run_demo.sh`), `README.md`, `.github/workflows/ci.yml`, GitHub push & 10 issues. | Full `pytest`, `ruff`, `mypy`, `bandit`, `terraform fmt/validate`, `tflint`, `checkov`, `helm lint`, `docker compose config`, and all GitHub Actions jobs green. |
