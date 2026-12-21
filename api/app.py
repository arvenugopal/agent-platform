from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel, Field

from core.network_loader import load_all_networks
from core.orchestrator import AgentOrchestrator
from mcp.catalog import build_mcp_catalog
from safety.opa_engine import AutonomyMode
from tools.registry import ToolRegistry

UI_PATH = Path(__file__).resolve().parent.parent / "ui/index.html"


class StartRunRequest(BaseModel):
    network_name: str
    prompt: str = Field(min_length=3)
    entity_ref: str = "component:default/customer-onboarding-svc"
    environment: Literal["sandbox", "dev", "stage", "prod"] = "dev"
    autonomy_override: AutonomyMode | None = None


class ApprovalDecisionRequest(BaseModel):
    approved: bool
    actor: str = "user:default/lead-sam"
    note: str = ""


class KillSwitchToggleRequest(BaseModel):
    active: bool
    reason: str = ""


def create_app() -> FastAPI:
    app = FastAPI(title="agent-platform", version="1.0.0")
    networks = load_all_networks()
    tools = ToolRegistry()
    mcp_servers = build_mcp_catalog(tools)
    orchestrator = AgentOrchestrator(networks=networks, tools=tools)

    @app.get("/", response_class=HTMLResponse)
    async def ui_home() -> str:
        if UI_PATH.exists():
            return UI_PATH.read_text(encoding="utf-8")
        return "<html><body><h1>agent-platform</h1></body></html>"

    @app.get("/healthz")
    async def healthz() -> dict[str, Any]:
        return {
            "status": "ok",
            "networks": sorted(networks.keys()),
            "mcp_servers": sorted(mcp_servers.keys()),
            "global_kill_switch": orchestrator.kill_switch.global_active,
        }

    @app.get("/api/v1/networks")
    async def list_networks() -> dict[str, Any]:
        return {
            "items": [
                {
                    "name": net.name,
                    "description": net.description,
                    "entrypoint": net.entrypoint,
                    "agents": [a.name for a in net.agents],
                }
                for net in networks.values()
            ]
        }

    @app.post("/api/v1/runs", status_code=201)
    async def start_run(body: StartRunRequest) -> dict[str, Any]:
        if body.network_name not in networks:
            raise HTTPException(status_code=404, detail=f"Network '{body.network_name}' not found")
        record = await orchestrator.start_run(
            network_name=body.network_name,
            prompt=body.prompt,
            entity_ref=body.entity_ref,
            environment=body.environment,
            autonomy_override=body.autonomy_override,
        )
        return record.model_dump()

    @app.get("/api/v1/runs")
    async def list_runs() -> dict[str, Any]:
        return {"items": [r.model_dump() for r in orchestrator.runs.values()]}

    @app.get("/api/v1/runs/{run_id}")
    async def get_run(run_id: str) -> dict[str, Any]:
        run = orchestrator.runs.get(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Run not found")
        return run.model_dump()

    @app.get("/api/v1/runs/{run_id}/stream")
    async def stream_run(run_id: str) -> StreamingResponse:
        run = orchestrator.runs.get(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Run not found")

        async def _events() -> AsyncIterator[str]:
            for trace in run.traces:
                yield f"data: {trace.model_dump_json()}\n\n"
            yield f"data: {{\"status\":\"{run.status}\",\"run_id\":\"{run.run_id}\"}}\n\n"

        return StreamingResponse(_events(), media_type="text/event-stream")

    @app.get("/api/v1/approvals")
    async def list_approvals(status: str | None = None) -> dict[str, Any]:
        valid_status = status if status in ("pending", "approved", "rejected") else None
        items = orchestrator.approvals.list_requests(valid_status)  # type: ignore[arg-type]
        return {"items": [item.model_dump() for item in items]}

    @app.post("/api/v1/approvals/{approval_id}/decision")
    async def decide_approval(approval_id: str, body: ApprovalDecisionRequest) -> dict[str, Any]:
        try:
            record = await orchestrator.resume_after_approval(
                approval_id,
                approved=body.approved,
                actor=body.actor,
                note=body.note,
            )
            return record.model_dump()
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/v1/kill-switch/global")
    async def toggle_global_kill(body: KillSwitchToggleRequest) -> dict[str, Any]:
        orchestrator.kill_switch.set_global(body.active, body.reason)
        return {"global_kill_switch": orchestrator.kill_switch.global_active}

    @app.post("/api/v1/kill-switch/runs/{run_id}")
    async def toggle_run_kill(run_id: str, body: KillSwitchToggleRequest) -> dict[str, Any]:
        orchestrator.kill_switch.set_run(run_id, body.active, body.reason)
        killed, reason = orchestrator.kill_switch.is_killed(run_id)
        return {"run_id": run_id, "killed": killed, "reason": reason}

    @app.get("/api/v1/audit")
    async def get_audit(run_id: str | None = None) -> dict[str, Any]:
        return {"items": [e.model_dump() for e in orchestrator.audit_log.entries(run_id)]}

    @app.get("/api/v1/audit/verify")
    async def verify_audit() -> dict[str, Any]:
        valid, seq = orchestrator.audit_log.verify_chain()
        return {"valid": valid, "first_corrupted_seq": seq}

    @app.post("/mcp/{server_name}")
    async def mcp_server_rpc(server_name: str, payload: dict[str, Any]) -> dict[str, Any]:
        if server_name == "networks":
            method = payload.get("method", "")
            req_id = payload.get("id", 1)
            if method == "tools/list":
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "tools": [
                            {
                                "name": f"network.{net.name}",
                                "description": net.description,
                            }
                            for net in networks.values()
                            if net.expose_as_mcp
                        ]
                    },
                }
            if method == "tools/call":
                params = payload.get("params") or {}
                tool_name = str(params.get("name", ""))
                net_name = tool_name.removeprefix("network.")
                if net_name not in networks:
                    return {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "error": {"code": -32601, "message": f"Unknown network tool '{tool_name}'"},
                    }
                args = dict(params.get("arguments") or {})
                default_entity = "component:default/customer-onboarding-svc"
                record = await orchestrator.start_run(
                    network_name=net_name,
                    prompt=str(args.get("prompt", f"Run {net_name} workflow")),
                    entity_ref=str(args.get("entity_ref", default_entity)),
                )
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"content": [{"type": "json", "json": record.model_dump()}]},
                }
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Unsupported method '{method}'"},
            }

        srv = mcp_servers.get(server_name)
        if srv is None:
            raise HTTPException(status_code=404, detail=f"MCP server '{server_name}' not found")
        return await srv.handle_jsonrpc(payload)

    app.state.orchestrator = orchestrator
    app.state.mcp_servers = mcp_servers
    return app


app = create_app()
