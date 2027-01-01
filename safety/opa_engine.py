from __future__ import annotations

import os
from typing import Literal

import httpx

from core.models import AgentSpec, PolicyDecision, ProposedAction

AutonomyMode = Literal["CRAWL", "WALK", "RUN"]

READ_ONLY_TOOL_PREFIXES = (
    "jira.get_",
    "github.get_",
    "github.list_",
    "kubernetes.get_",
    "aws.describe_",
    "azure.list_",
    "gcp.get_",
    "observability.get_",
    "observability.query_",
    "cloud_control_plane.",
)


def is_read_only_tool(tool_name: str) -> bool:
    if tool_name in {"pagerduty.get_oncall_engineer", "pagerduty.list_recent_incidents"}:
        return True
    return any(tool_name.startswith(prefix) for prefix in READ_ONLY_TOOL_PREFIXES)


class PortalAutonomyClient:
    """Fetches component CRAWL/WALK/RUN policy from ai-dev-portal with safe fallback."""

    def __init__(self, portal_base_url: str | None = None) -> None:
        self.portal_base_url = (
            portal_base_url or os.getenv("AI_DEV_PORTAL_URL", "")
        ).rstrip("/")

    async def get_autonomy_mode(
        self, entity_ref: str, fallback: AutonomyMode = "WALK"
    ) -> AutonomyMode:
        if not self.portal_base_url:
            return fallback
        parts = entity_ref.replace(":", "/").split("/")
        if len(parts) != 3:
            return fallback
        kind, ns, name = parts
        url = f"{self.portal_base_url}/api/autonomy/entities/{kind}/{ns}/{name}"
        try:
            async with httpx.AsyncClient(timeout=1.5) as client:
                resp = await client.get(url)
                if resp.status_code == 200:
                    mode = str(resp.json().get("mode", ""))
                    if mode == "CRAWL":
                        return "CRAWL"
                    if mode == "WALK":
                        return "WALK"
                    if mode == "RUN":
                        return "RUN"
        except Exception:
            return fallback
        return fallback


class OpaPolicyEngine:
    """Evaluates every proposed agent action deterministically before dispatch."""

    def __init__(self, portal_client: PortalAutonomyClient | None = None) -> None:
        self.portal_client = portal_client or PortalAutonomyClient()

    async def evaluate_action(
        self,
        action: ProposedAction,
        agent: AgentSpec,
        *,
        kill_switch_active: bool = False,
        prompt_injection_detected: bool = False,
        autonomy_override: AutonomyMode | None = None,
    ) -> PolicyDecision:
        autonomy_mode = autonomy_override or await self.portal_client.get_autonomy_mode(
            action.entity_ref
        )

        if kill_switch_active:
            return PolicyDecision(
                verdict="deny",
                reason="Kill switch is active; execution halted",
                autonomy_mode=autonomy_mode,
                required_approver_role="platform-team",
            )

        if action.tool_name not in agent.tools:
            return PolicyDecision(
                verdict="deny",
                reason=f"Tool '{action.tool_name}' is not in agent '{agent.name}' allow-list",
                autonomy_mode=autonomy_mode,
                required_approver_role="security-approvers",
            )

        read_only = is_read_only_tool(action.tool_name)
        if prompt_injection_detected and not read_only:
            return PolicyDecision(
                verdict="deny",
                reason="Prompt injection signal blocked mutating tool invocation",
                autonomy_mode=autonomy_mode,
                required_approver_role="security-approvers",
            )

        if read_only:
            return PolicyDecision(
                verdict="allow",
                reason=f"Read-only tool '{action.tool_name}' allowed under {autonomy_mode}",
                autonomy_mode=autonomy_mode,
                required_approver_role=None,
            )

        effective_critical = action.risk_tier == "critical" or action.environment == "prod"
        if effective_critical:
            if autonomy_mode == "CRAWL":
                return PolicyDecision(
                    verdict="deny",
                    reason="Critical/prod write action denied in CRAWL autonomy mode",
                    autonomy_mode=autonomy_mode,
                    required_approver_role="security-approvers",
                )
            return PolicyDecision(
                verdict="needs_approval",
                reason="Critical/prod action always requires human approver sign-off",
                autonomy_mode=autonomy_mode,
                required_approver_role="security-approvers",
            )

        if autonomy_mode == "RUN":
            return PolicyDecision(
                verdict="allow",
                reason=f"RUN mode allows validated non-prod action '{action.tool_name}'",
                autonomy_mode=autonomy_mode,
                required_approver_role=None,
            )

        return PolicyDecision(
            verdict="needs_approval",
            reason=f"Autonomy mode {autonomy_mode} requires human review for '{action.tool_name}'",
            autonomy_mode=autonomy_mode,
            required_approver_role="tech-leads",
        )
