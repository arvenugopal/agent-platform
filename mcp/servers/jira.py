from __future__ import annotations

from typing import Any

from mcp.base import McpServer, McpToolSpec


def create_jira_mcp() -> McpServer:
    server = McpServer("jira", "Jira issue tracking lookup and ticket commentary")

    async def get_issue(args: dict[str, Any]) -> dict[str, Any]:
        key = str(args.get("issue_key", "PLAT-101"))
        return {
            "key": key,
            "summary": "Add healthz telemetry & rate limits to onboarding API",
            "priority": "High",
            "status": "In Progress",
        }

    async def add_comment(args: dict[str, Any]) -> dict[str, Any]:
        return {"key": str(args.get("issue_key", "PLAT-101")), "comment_posted": True}

    server.register_tool(
        McpToolSpec("jira.get_issue", "Read Jira ticket details", True, {}, get_issue)
    )
    server.register_tool(
        McpToolSpec("jira.add_comment", "Post status note to Jira ticket", False, {}, add_comment)
    )
    return server
