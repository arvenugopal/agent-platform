"""Client for the Rust tool gateway (rust/ap-gateway).

When ``AP_TOOL_GATEWAY_URL`` is set, the orchestrator sends every MCP tool call through
the gateway instead of calling the in-process registry. The gateway re-checks the policy,
writes its own audit trail, and scrubs secrets from results. Built-in ``code.*`` tools
run in the sandbox and stay in-process.
"""

from __future__ import annotations

import hashlib
import hmac
import os
from typing import Any

import httpx

ERR_APPROVAL_REQUIRED = -32001
ERR_DENIED = -32003


class GatewayError(RuntimeError):
    """The gateway refused or failed a tool call."""

    def __init__(self, code: int, message: str, data: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.data = data or {}


def sign_approval(key: str, run_id: str, tool_name: str, approval_id: str) -> str:
    """HMAC-SHA256 over ``run_id|tool_name|approval_id``, the format the gateway checks."""
    msg = f"{run_id}|{tool_name}|{approval_id}".encode()
    return hmac.new(key.encode(), msg, hashlib.sha256).hexdigest()


def server_for_tool(tool_name: str) -> str:
    """MCP server that owns a tool: ``cloud_control_plane.x`` lives on ``cloud-control-plane``."""
    return tool_name.split(".", 1)[0].replace("_", "-")


class GatewayToolClient:
    def __init__(
        self,
        base_url: str | None = None,
        approval_key: str | None = None,
        timeout_s: float = 10.0,
    ) -> None:
        self.base_url = (base_url or os.getenv("AP_TOOL_GATEWAY_URL", "")).rstrip("/")
        self.approval_key = approval_key or os.getenv("GATEWAY_APPROVAL_KEY", "")
        self.timeout_s = timeout_s

    @classmethod
    def from_env(cls) -> GatewayToolClient | None:
        return cls() if os.getenv("AP_TOOL_GATEWAY_URL") else None

    async def call_tool(
        self,
        *,
        tool_name: str,
        arguments: dict[str, Any],
        network: str,
        agent: str,
        run_id: str,
        environment: str,
        autonomy_mode: str | None = None,
        prompt_injection: bool = False,
        approval_id: str | None = None,
    ) -> dict[str, Any]:
        headers = {
            "x-agent-network": network,
            "x-agent-name": agent,
            "x-run-id": run_id,
            "x-environment": environment,
            "x-prompt-injection": "true" if prompt_injection else "false",
        }
        if autonomy_mode:
            headers["x-autonomy-mode"] = autonomy_mode
        if approval_id and self.approval_key:
            headers["x-approval-id"] = approval_id
            headers["x-approval-signature"] = sign_approval(
                self.approval_key, run_id, tool_name, approval_id
            )
        body = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": tool_name, "arguments": arguments},
        }
        async with httpx.AsyncClient(timeout=self.timeout_s) as client:
            resp = await client.post(
                f"{self.base_url}/mcp/{server_for_tool(tool_name)}", json=body, headers=headers
            )
        resp.raise_for_status()
        payload = resp.json()
        if "error" in payload:
            err = payload["error"]
            raise GatewayError(
                int(err.get("code", 0)), str(err.get("message", "")), err.get("data")
            )
        content = payload.get("result", {}).get("content", [])
        if content and isinstance(content[0], dict) and "json" in content[0]:
            result: dict[str, Any] = content[0]["json"]
            return result
        return {"content": content}
