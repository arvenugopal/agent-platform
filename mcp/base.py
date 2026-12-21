from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from tools.registry import ToolRegistry

JsonRpcHandler = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


@dataclass(frozen=True)
class McpToolSpec:
    name: str
    description: str
    read_only: bool
    input_schema: dict[str, Any]
    handler: JsonRpcHandler


class McpServer:
    """Standard JSON-RPC 2.0 MCP server wrapper exposing tools to LangGraph and FastAPI."""

    def __init__(self, server_name: str, description: str) -> None:
        self.server_name = server_name
        self.description = description
        self._tools: dict[str, McpToolSpec] = {}

    def register_tool(self, spec: McpToolSpec) -> None:
        self._tools[spec.name] = spec

    def bind_to_registry(self, registry: ToolRegistry) -> None:
        for tool in self._tools.values():
            registry.register(tool.name, tool.handler)

    def tool_specs(self) -> list[dict[str, Any]]:
        return [
            {
                "name": t.name,
                "description": t.description,
                "readOnly": t.read_only,
                "inputSchema": t.input_schema,
            }
            for t in self._tools.values()
        ]

    async def handle_jsonrpc(self, payload: dict[str, Any]) -> dict[str, Any]:
        req_id = payload.get("id", 1)
        method = payload.get("method", "")
        params = payload.get("params") or {}

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "serverInfo": {"name": f"{self.server_name}-mcp", "version": "1.0.0"},
                    "capabilities": {"tools": {}},
                },
            }

        if method == "tools/list":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"tools": self.tool_specs()},
            }

        if method == "tools/call":
            tool_name = str(params.get("name", ""))
            args = dict(params.get("arguments") or {})
            spec = self._tools.get(tool_name)
            if spec is None:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Unknown tool '{tool_name}'"},
                }
            output = await spec.handler(args)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"content": [{"type": "json", "json": output}]},
            }

        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Unsupported MCP method '{method}'"},
        }
