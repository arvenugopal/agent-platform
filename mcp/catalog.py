from __future__ import annotations

from mcp.base import McpServer
from mcp.servers.aws import create_aws_mcp
from mcp.servers.azure import create_azure_mcp
from mcp.servers.cloud_control_plane import create_cloud_control_plane_mcp
from mcp.servers.gcp import create_gcp_mcp
from mcp.servers.github import create_github_mcp
from mcp.servers.jira import create_jira_mcp
from mcp.servers.kubernetes import create_kubernetes_mcp
from mcp.servers.observability import create_observability_mcp
from mcp.servers.pagerduty import create_pagerduty_mcp
from tools.registry import ToolRegistry


def build_mcp_catalog(registry: ToolRegistry | None = None) -> dict[str, McpServer]:
    """Instantiate all MCP servers and bind their tools into the registry."""
    servers: dict[str, McpServer] = {
        "github": create_github_mcp(),
        "jira": create_jira_mcp(),
        "kubernetes": create_kubernetes_mcp(),
        "aws": create_aws_mcp(),
        "azure": create_azure_mcp(),
        "gcp": create_gcp_mcp(),
        "pagerduty": create_pagerduty_mcp(),
        "observability": create_observability_mcp(),
        "cloud-control-plane": create_cloud_control_plane_mcp(),
    }
    if registry is not None:
        for srv in servers.values():
            srv.bind_to_registry(registry)
    return servers
