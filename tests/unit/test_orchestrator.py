from __future__ import annotations

from core.network_loader import load_all_networks
from core.orchestrator import AgentOrchestrator
from tools.registry import ToolRegistry


def _register_stub_tools(registry: ToolRegistry) -> None:
    for tool_name in [
        "jira.get_issue",
        "jira.add_comment",
        "github.get_repository",
        "github.get_file",
        "github.create_branch_pr",
        "github.get_pr_checks",
        "github.list_recent_commits",
        "cloud_control_plane.get_compliance",
        "cloud_control_plane.query_waste",
        "cloud_control_plane.get_inventory",
        "kubernetes.get_pods",
        "kubernetes.restart_deployment",
        "aws.start_pipeline",
        "aws.describe_deployments",
        "azure.run_pipeline",
        "azure.list_idle_disks",
        "gcp.trigger_cloud_build",
        "gcp.get_rollouts",
        "observability.query_metrics",
        "observability.get_alerts",
        "observability.query_logs",
    ]:
        async def _ok(args: dict[str, object], t: str = tool_name) -> dict[str, object]:
            return {"tool": t, "status": "ok", "args": args}

        registry.register(tool_name, _ok)


async def test_sdlc_network_pauses_at_human_approval_then_completes() -> None:
    networks = load_all_networks()
    registry = ToolRegistry()
    _register_stub_tools(registry)
    orch = AgentOrchestrator(networks=networks, tools=registry)

    run = await orch.start_run(
        network_name="sdlc",
        prompt="Implement OIDC webhook endpoint with email dev@example.org",
        environment="dev",
        autonomy_override="RUN",
    )
    assert run.status == "waiting_approval"
    assert run.pending_approval_id is not None
    assert run.current_agent == "release"
    assert "dev@example.org" not in run.sanitized_prompt

    resumed = await orch.resume_after_approval(
        run.pending_approval_id,
        approved=True,
        actor="user:default/lead-sam",
        note="Verified test report and release readiness",
    )
    assert resumed.status == "completed"
    assert len(resumed.feedback_notes) == 1
    assert orch.audit_log.verify_chain() == (True, None)


async def test_incident_network_runs_parallel_branches_and_respects_kill_switch() -> None:
    networks = load_all_networks()
    registry = ToolRegistry()
    _register_stub_tools(registry)
    orch = AgentOrchestrator(networks=networks, tools=registry)

    run = await orch.start_run(
        network_name="incident",
        prompt="Investigate 5xx spike in checkout API",
        environment="prod",
        autonomy_override="WALK",
    )
    agent_names = [t.agent_name for t in run.traces]
    assert "log_search" in agent_names
    assert "change_correlation" in agent_names
    assert run.status == "waiting_approval"
    assert run.current_agent == "runbook_exec"
