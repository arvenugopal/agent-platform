# `agent-platform` — Open-Source Enterprise Multi-Agent Platform

> **Reference Build Notice:** `agent-platform` is an open-source reference implementation designed for local Ollama/kind demonstrations, architecture evaluation, and CI guardrail validation using synthetic sample fixtures only.

---

## Product Statement

**What it is:** a safe engine for running teams of AI agents inside a company, on any cloud.

**Problem it solves:** single AI assistants can't handle multi-step work, and companies are afraid to let agents act because there are no limits, approvals or audit trail.

**Who uses it:** platform and AI teams (build agent networks), domain experts (design networks in YAML without coding), approvers (say yes or no to risky steps), security and audit (review what agents did).

**What it does:**
- Runs networks of specialist agents that work together on a task, defined in simple YAML.
- Ships three ready networks: software delivery (requirement to release), incident response, and cloud cost optimisation.
- Connects agents to real tools (GitHub, Jira, Kubernetes, AWS, Azure, GCP, monitoring) through MCP, and triggers each cloud's native pipeline.
- Checks every agent action against policy: allowed, needs a human yes, or blocked, based on risk and the team's autonomy level.
- Keeps private data out of prompts, caps cost per run, and has a kill switch.
- Records every prompt, tool call and decision in a tamper-evident audit log, and tests every network with evals before release.

**Outcomes to measure:** tasks completed by agents, eval pass rate, human approvals needed per task, cost per successful task, incidents caused by agents (target zero).

**Out of scope:** training models, the developer portal UI, cloud landing zones.

---

## Objective

Provide a Kubernetes-ready, cloud-agnostic multi-agent execution engine built on **LangGraph**, **LiteLLM**, **OPA**, and **MCP** that deploys identically onto **AWS EKS**, **Azure AKS**, and **GCP GKE** via a single Helm chart (`deploy/helm/agent-platform/`) and fails builds automatically if eval pass rates drop or red-team checks regress.

---

## Quick Start (Offline Zero-Key Demo)

### 1. Run Local Python Verification, Evals & SDLC Demo

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/pytest -v
.venv/bin/python -m evals.runner --fail-on-threshold
sh demo/run_demo.sh
```

### 2. Run API + Approvals UI + Local Ollama with Docker Compose

```bash
docker compose -f demo/docker-compose.yml up --build
# UI & API available at http://localhost:8000
```

### 3. Bootstrap Local Kubernetes (`kind` with Sandbox Worker Node)

```bash
kind create cluster --config demo/kind-config.yaml
helm lint deploy/helm/agent-platform
```

---

### Read-only incident triage

Start the API with `uvicorn api.app:app` and query the synthetic on-call rotation
and history for a service. The demo uses no PagerDuty account or API key.

```sh
for tool in get_oncall_engineer list_recent_incidents; do
  curl -s http://127.0.0.1:8000/mcp/pagerduty -H 'Content-Type: application/json' \
    -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"pagerduty.'"${tool}"'","arguments":{"service":"payment-gateway"}}}'
done
```

The two calls return the synthetic engineer `primary-payments` and incident
`INC-102` in the MCP result content. An explicit `service` takes precedence
over the component name in `entity_ref`. Omitting both selects
`customer-onboarding-svc`. An unknown service returns a null engineer and no
incidents. History is newest first and accepts an integer `limit` from 1 to 20
(default 5). The incident triage agent has both tools available. The demo
orchestrator still calls only the first listed tool (Jira) automatically.

## Architecture Summary

Detailed C4 Context, Container, and *"Full SDLC Run with Approval"* sequence diagrams are documented in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), paired with threat analysis in [`docs/threat-model.md`](docs/threat-model.md) and ADRs in [`docs/adr/`](docs/adr/):

1. **YAML Networks as Data (`networks/*.yaml`):** Validated on load via `core/network_loader.py` (`sdlc`, `incident` with parallel fan-out, `cost-optimiser`).
2. **LangGraph Orchestrator (`core/orchestrator.py`):** Compiles typed `StateGraph` workflows, routes through `allowed_downstream_agents`, pauses at OPA `needs_approval` interrupts, resumes on human approval, and captures SRE learnings.
3. **9 MCP Servers + Exposed Network MCP Endpoint (`mcp/`):** `github`, `jira`, `kubernetes`, `aws` (`StartPipelineExecution`), `azure` (`runPipeline`), `gcp` (`Cloud Build / Cloud Deploy`), `observability` (Prometheus/Loki), `pagerduty` (on-call and incidents), and `cloud-control-plane` (`FOCUS` waste & inventory), plus `/mcp/networks`.
4. **Safety Stack (`safety/`):**
   * `agent_actions.rego` + `opa_engine.py` reading `CRAWL / WALK / RUN` tiers from `ai-dev-portal`.
   * `PrivateDataChannel` redacting credentials and PII before prompts reach `LiteLLM`.
   * `KillSwitchRegistry` (per-run & global), `BudgetTracker`, Slack/Teams webhooks (`approvals.py`), and SHA-256 `HashChainedAuditLog` (`verify_chain()`).
   * Sandboxed Pod runner (`gVisor` / `Kata` `runtimeClassName`).

---

## Cross-Cloud Infrastructure & Native CI/CD (with Mandatory Eval Gate)

| Layer | AWS | Azure | GCP |
|---|---|---|---|
| **Kubernetes & Sandbox Pool** | EKS Private Cluster + `sandbox` node group | AKS Private Cluster + `KataVmIsolation` pool | GKE Private Cluster + `gvisor` sandbox pool |
| **State & Cache** | RDS PostgreSQL + ElastiCache Redis | Azure PG Flexible Server + Redis Cache | Cloud SQL PG + Memorystore Redis |
| **CI/CD Engine** | CodeConnections -> CodePipeline V2 -> CodeBuild | Azure Pipelines WIF multi-stage YAML | Cloud Build -> Cloud Deploy (`requireApproval` prod) |
| **Release Gate** | `evals.runner --fail-on-threshold` + Trivy + Cosign | `evals.runner --fail-on-threshold` + Trivy + Cosign | `evals.runner --fail-on-threshold` + Trivy + Cosign |
| **Helm Values Overlay** | [`values-aws.yaml`](deploy/helm/agent-platform/values-aws.yaml) | [`values-azure.yaml`](deploy/helm/agent-platform/values-azure.yaml) | [`values-gcp.yaml`](deploy/helm/agent-platform/values-gcp.yaml) |

---

## Peer Platform Repositories (3-Repo Architecture)

1. **`cloud-control-plane`** (`arvenugopal/cloud-control-plane`): Landing zones, Crossplane provisioning, FOCUS billing aggregation, and compliance/drift APIs read by `mcp/servers/cloud_control_plane.py`.
2. **`ai-dev-portal`** (`arvenugopal/ai-dev-portal`): Backstage developer catalog, golden paths, DORA metrics, and the Autonomy Policy API read by `safety/opa_engine.py`.
3. **`agent-platform`** *(this repository)*: Safe autonomous agent network engine orchestrating SDLC, incident response, and FinOps workflows.

---

## License & Community

- Licensed under the [Apache License 2.0](LICENSE).
- See [CONTRIBUTING.md](CONTRIBUTING.md), [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md), [SECURITY.md](SECURITY.md), and [`docs/good-first-issues.md`](docs/good-first-issues.md).
