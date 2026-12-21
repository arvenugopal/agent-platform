from __future__ import annotations

from typing import Any

from mcp.base import McpServer, McpToolSpec


def create_cloud_control_plane_mcp() -> McpServer:
    server = McpServer(
        "cloud-control-plane",
        "Reads inventory, FOCUS FinOps waste, and OPA/Kyverno compliance from cloud-control-plane",
    )

    async def get_compliance(args: dict[str, Any]) -> dict[str, Any]:
        return {"compliant_percent": 92.5, "failing_checks": ["missing_cost_center_tag_dev"]}

    async def get_inventory(args: dict[str, Any]) -> dict[str, Any]:
        return {"resources": 14, "clouds": ["aws", "azure", "gcp"]}

    async def query_waste(args: dict[str, Any]) -> dict[str, Any]:
        return {
            "waste_count": 2,
            "potential_monthly_savings_usd": 143.0,
            "items": [{"resource": "orphan-disk-dev", "savings_usd": 48.0}],
        }

    server.register_tool(
        McpToolSpec(
            "cloud_control_plane.get_compliance",
            "Query compliance score from cloud-control-plane",
            True,
            {},
            get_compliance,
        )
    )
    server.register_tool(
        McpToolSpec(
            "cloud_control_plane.get_inventory",
            "Query multi-cloud inventory",
            True,
            {},
            get_inventory,
        )
    )
    server.register_tool(
        McpToolSpec(
            "cloud_control_plane.query_waste",
            "Query FOCUS idle cost optimization findings",
            True,
            {},
            query_waste,
        )
    )
    return server
