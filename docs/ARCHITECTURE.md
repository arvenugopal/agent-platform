# Architecture — Enterprise Multi-Agent Platform (`agent-platform`)

> **Reference Build Notice:** `agent-platform` is an open-source reference build intended for evaluation, local Ollama/kind demos, and multi-cloud Kubernetes architecture bootstrapping using synthetic sample data. Validate secrets, OPA bundles, and network egress rules before organization-wide deployment.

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

## Multi-Repo Enterprise Platform Boundaries

`agent-platform` collaborates over explicit HTTP and MCP interfaces with two sibling open-source repositories:

1. **`cloud-control-plane` (`arvenugopal/cloud-control-plane`):** Queried via its MCP server (`mcp/cloud_control_plane/`) by the `cost-optimiser` and `incident` networks to read live multi-cloud inventory, FOCUS billing waste, and drift status.
2. **`ai-dev-portal` (`arvenugopal/ai-dev-portal`):** Queried by OPA (`safety/opa_engine.py`) at `/api/autonomy/entities/:kind/:namespace/:name` so each service's `CRAWL / WALK / RUN` mode governs how freely agents act; also hosts Backstage catalog entities, plugins, and templates from `backstage/`.
3. **`agent-platform` *(this repository)*:** Executes schema-validated YAML agent networks through LangGraph, mediates model calls through LiteLLM, enforces OPA/approvals/kill-switch/hash-chained audit, exposes each network as an MCP server, and triggers native AWS/Azure/GCP delivery pipelines.

---

## C4 Level 1 — System Context Diagram

```mermaid
flowchart TB
    subgraph Users["Personas"]
        PLAT["Platform / AI Engineers (Define Tools, Infra & Policies)"]
        DOM["Domain Experts (Author YAML Agent Networks)"]
        APPR["Human Approvers (Review & Approve Risky Steps via UI / Webhook)"]
        SEC["Security & Audit (Inspect Hash-Chained Audit & Red-Team Evals)"]
    end

    AGP["agent-platform (LangGraph Runtime, OPA Safety, MCP & Approvals)"]

    subgraph Ecosystem["External Systems & Peer Platforms"]
        PORTAL["ai-dev-portal (Backstage Autonomy Tier API & Plugins)"]
        CCP["cloud-control-plane (FOCUS Cost & Inventory MCP)"]
        LLM["LiteLLM Gateway (Bedrock / Anthropic / OpenAI / Local Ollama)"]
        TOOLS["Operational Systems (GitHub, Jira, Kubernetes, Prometheus/Loki)"]
        CLOUDS["Native Cloud CI/CD (AWS CodePipeline, Azure Pipelines, GCP Cloud Build / Deploy)"]
        LANGFUSE["OpenTelemetry -> Langfuse Observability"]
    end

    PLAT -->|"Configures MCP tools & OPA rules"| AGP
    DOM -->|"Submits YAML networks"| AGP
    APPR -->|"Approves / rejects interrupts"| AGP
    SEC -->|"Audits tamper-evident logs & evals"| AGP

    AGP -->|"Reads CRAWL/WALK/RUN tier"| PORTAL
    AGP -->|"Reads cloud inventory & cost waste"| CCP
    AGP -->|"Routes prompts with budgets"| LLM
    AGP -->|"Executes scoped MCP calls"| TOOLS
    AGP -->|"Triggers native releases"| CLOUDS
    AGP -->|"Exports OTLP spans & token cost"| LANGFUSE
```

---

## C4 Level 2 — Container Diagram

```mermaid
flowchart LR
    UI["Approval & Run UI (ui/)"]
    CLIENT["API / MCP Client or CLI"]

    subgraph Core["agent-platform Core Services"]
        API["FastAPI Server (api/: Runs, SSE/Stream, Approvals, MCP Endpoint)"]
        ORCH["LangGraph Orchestrator & YAML Loader (core/)"]
        SAFETY["Safety Engine (OPA Policy, Approvals Store, Kill Switch, SHA-256 Audit Chain)"]
        SANDBOX["gVisor / Kata Pod Code Sandbox Runner"]
    end

    subgraph Ecosystem["Tool & Model Mesh"]
        GW["LiteLLM Model Gateway (gateway/)"]
        MCP["9 MCP Tool Servers (GitHub, Jira, K8s, AWS, Azure, GCP, Obs, PagerDuty, CCP)"]
    end

    subgraph Backing["State, Queues & Telemetry"]
        PG["PostgreSQL (LangGraph Checkpoints & Hash-Chained Audit Log)"]
        REDIS["Redis (Execution & Approval Queue)"]
        OBJ["Object Storage (Eval Reports & Run Artifacts)"]
        OTEL["OTel / Langfuse Telemetry Sink"]
    end

    UI -->|"HTTPS REST / Stream"| API
    CLIENT -->|"REST & MCP JSON-RPC"| API
    API -->|"Validates & starts network"| ORCH
    ORCH <-->|"Checkpoint & interrupt state"| PG
    ORCH -->|"Step / tool authorization"| SAFETY
    SAFETY -->|"Persists SHA-256 hash chain"| PG
    ORCH -->|"Model chat calls"| GW
    ORCH -->|"Scoped MCP invocations"| MCP
    ORCH -->|"Isolated code verification"| SANDBOX
    ORCH -->|"Async task queue"| REDIS
    ORCH -->|"Stores eval & release artifacts"| OBJ
    Core -->|"OTLP spans"| OTEL
```

---

## Sequence Diagram — Full `sdlc` Run with OPA Gate & Human Approval

Traces the `sdlc` YAML network (`Intent -> Architecture -> Coding -> QA -> Verifier -> Approval Gate -> Release -> SRE Feedback`) executing a gated software delivery workflow:

```mermaid
sequenceDiagram
    actor User as Platform User / Backstage
    participant API as FastAPI + MCP Endpoint
    participant Orch as LangGraph Orchestrator
    participant OPA as Safety Engine (OPA + Portal Autonomy API)
    participant Port as ai-dev-portal (Autonomy API)
    participant MCP as MCP Tool Servers (GitHub / K8s / Cloud CI)
    participant GW as LiteLLM Gateway (Budget Guarded)
    participant Log as Hash-Chained Audit Log (Postgres)
    actor Appr as Human Approver (UI / Webhook)

    User->>API: POST /api/v1/runs {network: "sdlc", targetComponent: "customer-onboarding-svc", prompt}
    API->>API: Strip PII / secrets into Private Data Channel (never sent to LLM)
    API->>Orch: Start checkpointed LangGraph run
    Orch->>Log: Append RUN_STARTED (prev_hash -> hash_0)

    Orch->>GW: Invoke Intent & Architecture specialist agents (fallback + budget check)
    GW-->>Orch: User stories + OpenAPI spec + threat checks
    Orch->>GW: Invoke Coding & QA agents (propose PR patch + tests)
    Orch->>Orch: Execute independent Verifier agent in gVisor sandbox

    Orch->>OPA: Check action {tool: "cloud_deploy.release", riskTier: "critical", env: "prod"}
    OPA->>Port: GET /api/autonomy/entities/component/default/customer-onboarding-svc
    Port-->>OPA: {mode: "WALK", riskTier: "medium"}
    OPA-->>Orch: Verdict = NEEDS_APPROVAL (prod deployment requires human approval)
    Orch->>Log: Append APPROVAL_REQUESTED (hash_n)
    Orch-->>API: Interrupt run state -> checkpoint in Postgres & emit Slack/Teams webhook

    Appr->>API: POST /api/v1/approvals/{id}/decision {approved: true, actor: "lead-sam"}
    API->>Log: Append APPROVAL_GRANTED (hash_n+1)
    API->>Orch: Resume checkpointed LangGraph graph

    Orch->>MCP: Release agent invokes Cloud Deploy / CodePipeline / Azure Pipelines API
    MCP-->>Orch: {pipelineRunId: "rel-402", status: "succeeded"}
    Orch->>GW: SRE specialist captures post-deploy SLO & feeds learnings to Intent memory
    Orch->>Log: Append RUN_COMPLETED (hash_final)
    API-->>User: Complete release evidence, audit hash & token cost
```

---

## Agent Network Design (YAML-as-Data)

Domain experts author networks in `networks/*.yaml`, validated on load by `core/network_loader.py` against a strict Pydantic/JSON Schema:
- **`networks/sdlc.yaml`:** `front_router -> intent -> architecture -> coding -> qa -> verifier -> release -> sre` (with SRE feedback edge back to `intent`).
- **`networks/incident.yaml`:** `triage -> parallel(log_search, change_correlation) -> diagnosis -> runbook_exec (OPA human approval)`.
- **`networks/cost-optimiser.yaml`:** `cost_reader (cloud-control-plane MCP) -> rightsizing_analyst -> pr_proposer (OPA approval/WALK)`.

Each agent definition declares: `name`, `role`, `instructions`, `model`, `tools[]`, `allowed_downstream_agents[]`, `max_steps`, `token_budget`, and `risk_tier` (`low | medium | critical`).

---

## Private Data Channel & Tamper-Evident Audit Chain

1. **Private Data Channel:** Sensitive identifiers (tokens, customer tax IDs, raw credentials) matched before LLM calls are replaced by typed opaque tokens (`[REDACTED_SECRET_1]`, `[PII_TOKEN_2]`) in `safety/privacy.py` and held only inside an ephemeral execution-local vault (`PrivateDataChannel`) accessible to authorized deterministic MCP tools — **never placed into LLM prompts**.
2. **SHA-256 Hash-Chained Audit Log:** Every row `(seq, run_id, event_type, actor, payload_json, prev_hash, entry_hash)` computes `entry_hash = SHA256(prev_hash + canonical_payload + timestamp)`. `verify_audit_chain()` checks integrity across the entire table; any tampering immediately fails verification.
3. **Cross-Cloud Helm Deployment:** One chart (`deploy/helm/agent-platform/`) runs identically on AWS EKS, Azure AKS, and GCP GKE by swapping `values-aws.yaml` (EKS Pod Identity, GP3, ALB), `values-azure.yaml` (Azure Workload Identity, Managed CSI, AppGW), or `values-gcp.yaml` (GKE Workload Identity, Standard-RWO, GCE Ingress) plus a dedicated **sandbox node pool** (`gvisor` / `kata` RuntimeClass) for untrusted code execution.

---

## Planned Architecture Decision Records (`docs/adr/`)

1. **`ADR-001`: Orchestrate Multi-Agent Workflows on LangGraph** — Typed state graphs, parallel branches, native human-in-the-loop interrupts, and durable PostgreSQL checkpointing.
2. **`ADR-002`: Author Agent Networks in Schema-Validated YAML** — Separates domain workflow topology (`networks/*.yaml`) from Python runtime mechanics so platform and domain teams iterate safely without editing orchestrator code.
3. **`ADR-003`: Enforce Agent Action Boundaries with OPA** — Combines per-tool risk tiers, global/run kill switch state, and component autonomy fetched from `ai-dev-portal` in declarative Rego policies.
4. **`ADR-004`: Persist Security Events in a SHA-256 Hash-Chained Audit Log** — Guarantees tamper detection across prompts, tool calls, redactions, and human approval verdicts.
