from __future__ import annotations

from typing import Any

from mcp.base import McpServer, McpToolSpec


def create_azure_mcp() -> McpServer:
    server = McpServer("azure", "Azure FinOps resource inspection and Azure Pipelines run triggers")

    async def list_idle_disks(args: dict[str, Any]) -> dict[str, Any]:
        return {
            "idle_disks": [{"name": "orphan-disk-dev", "size_gb": 128, "est_savings_usd": 48.0}]
        }

    async def run_pipeline(args: dict[str, Any]) -> dict[str, Any]:
        return {
            "action": "azure-pipelines.runs.runPipeline",
            "pipelineId": str(args.get("pipeline_id", "42")),
            "runState": "inProgress",
        }

    server.register_tool(
        McpToolSpec(
            "azure.list_idle_disks",
            "List unattached managed disks (read-only)",
            True,
            {},
            list_idle_disks,
        )
    )
    server.register_tool(
        McpToolSpec(
            "azure.run_pipeline",
            "Trigger Azure Pipelines multi-stage YAML run",
            False,
            {},
            run_pipeline,
        )
    )
    return server
