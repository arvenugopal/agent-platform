from __future__ import annotations

from typing import Any

from mcp.base import McpServer, McpToolSpec


def create_gcp_mcp() -> McpServer:
    server = McpServer("gcp", "GCP Cloud Build triggers and Cloud Deploy release management")

    async def get_rollouts(args: dict[str, Any]) -> dict[str, Any]:
        return {
            "deliveryPipeline": "customer-onboarding-clouddeploy",
            "latestRollout": "rel-401",
            "target": "stage",
            "state": "SUCCEEDED",
        }

    async def trigger_cloud_build(args: dict[str, Any]) -> dict[str, Any]:
        return {
            "action": "cloudbuild.triggers.run + clouddeploy.releases.create",
            "releaseId": "rel-402",
            "prodRequireApproval": True,
        }

    server.register_tool(
        McpToolSpec("gcp.get_rollouts", "Read latest Cloud Deploy rollouts", True, {}, get_rollouts)
    )
    server.register_tool(
        McpToolSpec(
            "gcp.trigger_cloud_build",
            "Run GCP Cloud Build trigger and create Cloud Deploy release",
            False,
            {},
            trigger_cloud_build,
        )
    )
    return server
