# `agent-platform` — Demo Guide

> **Reference Build:** Runs locally using deterministic mock models or local Ollama (`kind` optional). No cloud account or paid LLM API key is required.

---

## 1. Quick Live Web UI Demo (`http://localhost:8000`)

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn api.app:create_app --factory --port 8000
```

Open **`http://localhost:8000`** in your browser and follow this 3-minute walkthrough:

1. **Start Agent Network Run:**
   - Choose `sdlc` (8-agent software delivery chain with independent verifier), `incident` (parallel triage), or `cost-optimiser`.
   - Enter a prompt (e.g., `Implement OIDC webhook endpoint with tests`) and click **Launch Network**.
   - Show that execution pauses cleanly at `waiting_approval` when OPA requires human sign-off for risky/prod actions.
2. **Human Approvals Inbox:**
   - Click **Refresh Inbox** and **Approve** to resume the run through completion.
3. **Kill Switch & Hash-Chained Audit:**
   - Click **Verify SHA-256 Audit Chain** to prove every prompt, OPA decision, approval, and tool call is cryptographically linked and tamper-evident.

---

## 2. 2-Minute Terminal Eval Gate & Red-Team Demo

```bash
# Run pytest unit, MCP contract, and prompt-injection red-team tests (20 tests)
.venv/bin/pytest -v

# Run YAML eval suite & enforce release threshold gate (7/7 cases)
.venv/bin/python -m evals.runner --fail-on-threshold

# Run end-to-end offline SDLC demo (includes AWS key redaction + approval + audit verify)
sh demo/run_demo.sh
```

What `sh demo/run_demo.sh` demonstrates:
- Scrubs `AKIAIOSFODNN7EXAMPLE` into `[REDACTED_AWS_KEY_1]` via `PrivateDataChannel` before prompts reach any model.
- Executes 8 LangGraph steps with OPA gating and human approval resume.
- Confirms `audit_chain_valid: true` and `eval_gate_passed: true`.

---

## 3. Full Container + Ollama + `kind` Demo

```bash
# Run API + UI + local Ollama container
docker compose -f demo/docker-compose.yml up --build

# Optional: bootstrap local kind cluster with a dedicated sandbox worker node & lint Helm chart
kind create cluster --config demo/kind-config.yaml
helm lint deploy/helm/agent-platform
```

---

## 4. Connected 3-Repo Demo Flow

1. [`cloud-control-plane`](https://github.com/arvenugopal/cloud-control-plane) provides cost waste and compliance telemetry via MCP (`mcp/servers/cloud_control_plane.py`).
2. [`ai-dev-portal`](https://github.com/arvenugopal/ai-dev-portal) sets per-service `CRAWL / WALK / RUN` autonomy tiers read by `safety/opa_engine.py`.
3. `agent-platform` executes governed multi-agent workflows across AWS, Azure, and GCP native pipelines.
