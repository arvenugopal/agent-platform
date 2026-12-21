from __future__ import annotations

from typing import Any

from mcp.base import McpServer, McpToolSpec


def create_github_mcp() -> McpServer:
    server = McpServer("github", "GitHub repositories, commits, PR checks, and branch PR creation")

    async def get_repo(args: dict[str, Any]) -> dict[str, Any]:
        repo = str(args.get("repo", "sample-org/customer-onboarding-svc"))
        return {"repo": repo, "default_branch": "main", "visibility": "private"}

    async def get_file(args: dict[str, Any]) -> dict[str, Any]:
        return {"path": str(args.get("path", "README.md")), "sha": "abc123", "size_bytes": 420}

    async def list_commits(args: dict[str, Any]) -> dict[str, Any]:
        return {
            "commits": [
                {"sha": "f1a2b3", "message": "bump db pool max connections", "author": "dev-alex"}
            ]
        }

    async def get_pr_checks(args: dict[str, Any]) -> dict[str, Any]:
        return {"all_passed": True, "checks": ["ruff", "pytest", "semgrep", "trivy", "checkov"]}

    async def create_pr(args: dict[str, Any]) -> dict[str, Any]:
        return {
            "pr_number": 42,
            "branch": "agent/proposed-change",
            "url": "https://github.com/sample-org/customer-onboarding-svc/pull/42",
        }

    for spec in [
        McpToolSpec("github.get_repository", "Inspect repository metadata", True, {}, get_repo),
        McpToolSpec("github.get_file", "Fetch repository file metadata", True, {}, get_file),
        McpToolSpec("github.list_recent_commits", "List latest commits", True, {}, list_commits),
        McpToolSpec("github.get_pr_checks", "Read PR CI check status", True, {}, get_pr_checks),
        McpToolSpec("github.create_branch_pr", "Open draft pull request", False, {}, create_pr),
    ]:
        server.register_tool(spec)
    return server
