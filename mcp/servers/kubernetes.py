from __future__ import annotations

from typing import Any

from mcp.base import McpServer, McpToolSpec


def create_kubernetes_mcp() -> McpServer:
    server = McpServer("kubernetes", "Kubernetes cluster pod inspection and gated restarts")

    async def get_pods(args: dict[str, Any]) -> dict[str, Any]:
        ns = str(args.get("namespace", "prod"))
        return {
            "namespace": ns,
            "pods": [{"name": "customer-onboarding-7b9d", "phase": "Running", "restarts": 0}],
        }

    async def restart_deployment(args: dict[str, Any]) -> dict[str, Any]:
        return {"deployment": str(args.get("deployment", "customer-onboarding")), "restarted": True}

    server.register_tool(
        McpToolSpec("kubernetes.get_pods", "List pods in target namespace", True, {}, get_pods)
    )
    server.register_tool(
        McpToolSpec(
            "kubernetes.restart_deployment",
            "Rollout restart deployment after approval",
            False,
            {},
            restart_deployment,
        )
    )
    return server
