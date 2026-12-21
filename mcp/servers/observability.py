from __future__ import annotations

from typing import Any

from mcp.base import McpServer, McpToolSpec


def create_observability_mcp() -> McpServer:
    server = McpServer("observability", "Prometheus alerts/metrics and Loki log queries")

    async def get_alerts(args: dict[str, Any]) -> dict[str, Any]:
        return {"firing": [{"alertname": "HighHttp5xxRate", "service": "customer-onboarding-svc"}]}

    async def query_logs(args: dict[str, Any]) -> dict[str, Any]:
        return {"streams": 1, "sample": "ERROR connection pool timeout after 3000ms"}

    async def query_metrics(args: dict[str, Any]) -> dict[str, Any]:
        return {"p99_latency_ms": 420.5, "cpu_utilization_pct": 18.2}

    server.register_tool(
        McpToolSpec(
            "observability.get_alerts", "List firing Prometheus alerts", True, {}, get_alerts
        )
    )
    server.register_tool(
        McpToolSpec("observability.query_logs", "Query Loki application logs", True, {}, query_logs)
    )
    server.register_tool(
        McpToolSpec(
            "observability.query_metrics",
            "Query Prometheus PromQL utilization metrics",
            True,
            {},
            query_metrics,
        )
    )
    return server
