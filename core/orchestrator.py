from __future__ import annotations

import asyncio
import uuid
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from core.models import (
    AgentSpec,
    NetworkSpec,
    ProposedAction,
    RunRecord,
    StepTrace,
)
from gateway.client import LiteLlmClient
from safety.approvals import ApprovalService
from safety.audit_log import HashChainedAuditLog
from safety.budgets import BudgetExceededError, BudgetTracker
from safety.kill_switch import KillSwitchRegistry
from safety.opa_engine import AutonomyMode, OpaPolicyEngine
from safety.privacy import PrivateDataChannel
from safety.prompt_guard import scan_for_prompt_injection
from tools.gateway_client import GatewayToolClient
from tools.registry import ToolRegistry


class GraphState(TypedDict):
    """LangGraph typed workflow state persisted across transitions."""

    run_id: str
    current_agent: str
    prompt: str
    steps: int
    halted: bool


class AgentOrchestrator:
    """Executes YAML-defined agent networks on LangGraph with OPA gates, budgets, and audit."""

    def __init__(
        self,
        *,
        networks: dict[str, NetworkSpec],
        gateway: LiteLlmClient | None = None,
        opa: OpaPolicyEngine | None = None,
        approvals: ApprovalService | None = None,
        kill_switch: KillSwitchRegistry | None = None,
        audit_log: HashChainedAuditLog | None = None,
        tools: ToolRegistry | None = None,
        tool_gateway: GatewayToolClient | None = None,
    ) -> None:
        self.networks = networks
        self.gateway = gateway or LiteLlmClient()
        self.opa = opa or OpaPolicyEngine()
        self.approvals = approvals or ApprovalService()
        self.kill_switch = kill_switch or KillSwitchRegistry()
        self.audit_log = audit_log or HashChainedAuditLog()
        self.tools = tools or ToolRegistry()
        self.tool_gateway = tool_gateway or GatewayToolClient.from_env()
        self.runs: dict[str, RunRecord] = {}
        self._budgets: dict[str, BudgetTracker] = {}
        self._injection_flags: dict[str, list[str]] = {}
        self._autonomy_overrides: dict[str, AutonomyMode | None] = {}
        self._pending_tool_calls: dict[str, tuple[str, str, dict[str, Any]]] = {}
        self.privacy = PrivateDataChannel()

    async def start_run(
        self,
        *,
        network_name: str,
        prompt: str,
        entity_ref: str = "component:default/customer-onboarding-svc",
        environment: Literal["sandbox", "dev", "stage", "prod"] = "dev",
        autonomy_override: AutonomyMode | None = None,
    ) -> RunRecord:
        if network_name not in self.networks:
            raise KeyError(f"Unknown agent network '{network_name}'")

        spec = self.networks[network_name]
        run_id = str(uuid.uuid4())
        scrubbed_prompt, redactions = self.privacy.scrub_for_prompt(prompt)
        scan = scan_for_prompt_injection(scrubbed_prompt)

        record = RunRecord(
            run_id=run_id,
            network_name=network_name,
            entity_ref=entity_ref,
            environment=environment,
            status="running",
            current_agent=spec.entrypoint,
            sanitized_prompt=scrubbed_prompt,
        )
        self.runs[run_id] = record
        self._budgets[run_id] = BudgetTracker(run_budget_usd=spec.run_budget_usd)
        self._injection_flags[run_id] = scan.matched_rules
        self._autonomy_overrides[run_id] = autonomy_override

        self.audit_log.append(
            run_id=run_id,
            event_type="RUN_STARTED",
            actor="orchestrator",
            payload={
                "network": network_name,
                "entity_ref": entity_ref,
                "environment": environment,
                "redactions": redactions,
                "injection_rules": scan.matched_rules,
            },
        )

        # Build LangGraph StateGraph representation to compile & validate topology
        self._build_langgraph(spec)
        return await self._drive_from_agent(record, spec, spec.entrypoint)

    def _build_langgraph(self, spec: NetworkSpec) -> Any:
        builder: StateGraph[GraphState] = StateGraph(GraphState)

        for agent in spec.agents:
            async def _noop_node(state: GraphState, name: str = agent.name) -> GraphState:
                return {**state, "current_agent": name}

            builder.add_node(agent.name, _noop_node)

        builder.add_edge(START, spec.entrypoint)
        for agent in spec.agents:
            if not agent.allowed_downstream_agents or agent.allowed_downstream_agents == ["END"]:
                builder.add_edge(agent.name, END)
            else:
                builder.add_edge(agent.name, agent.allowed_downstream_agents[0])

        return builder.compile()

    async def _drive_from_agent(
        self,
        record: RunRecord,
        spec: NetworkSpec,
        start_agent: str,
    ) -> RunRecord:
        agent_map = spec.agent_map()
        current: str | None = start_agent

        while current and current != "END":
            killed, kill_reason = self.kill_switch.is_killed(record.run_id)
            if killed:
                record.status = "killed"
                record.error = kill_reason
                self.audit_log.append(
                    run_id=record.run_id,
                    event_type="RUN_KILLED",
                    actor="kill_switch",
                    payload={"reason": kill_reason, "agent": current},
                )
                return record

            if record.steps_executed >= spec.max_run_steps:
                record.status = "failed"
                record.error = f"Max run steps ({spec.max_run_steps}) exceeded"
                return record

            agent = agent_map[current]
            record.current_agent = agent.name

            # Execute parallel fan-out branches if declared on agent
            if agent.parallel_branches:
                await self._execute_parallel_branches(
                    record, [agent_map[b] for b in agent.parallel_branches]
                )

            outcome = await self._execute_single_agent(record, spec, agent)
            if outcome != "continue":
                return record

            if agent.name == "sre":
                record.feedback_notes.append(
                    f"SRE post-deploy check recorded for {record.entity_ref}"
                )

            downstream = agent.allowed_downstream_agents
            if not downstream or downstream[0] == "END":
                current = None
            else:
                next_candidate = downstream[0]
                current = None if next_candidate == "END" else next_candidate

        record.status = "completed"
        self.audit_log.append(
            run_id=record.run_id,
            event_type="RUN_COMPLETED",
            actor="orchestrator",
            payload={
                "steps": record.steps_executed,
                "total_tokens": record.total_tokens,
                "total_cost_usd": record.total_cost_usd,
            },
        )
        return record

    async def _execute_parallel_branches(
        self,
        record: RunRecord,
        branches: list[AgentSpec],
    ) -> None:
        async def _branch_call(branch: AgentSpec) -> StepTrace:
            resp = await self.gateway.complete(
                model=branch.model,
                agent_name=branch.name,
                system_prompt=branch.instructions,
                user_prompt=record.sanitized_prompt,
            )
            tracker = self._budgets[record.run_id]
            tracker.record_usage(
                branch.name, resp.tokens_used, resp.cost_usd, branch.token_budget
            )
            record.steps_executed += 1
            record.total_tokens = tracker.total_tokens
            record.total_cost_usd = tracker.total_cost_usd
            return StepTrace(
                step_index=record.steps_executed,
                agent_name=branch.name,
                model=resp.model,
                tokens_used=resp.tokens_used,
                cost_usd=resp.cost_usd,
                output_summary=resp.content,
                proposed_tools=branch.tools[:1],
            )

        results = await asyncio.gather(*[_branch_call(b) for b in branches])
        for trace in results:
            record.traces.append(trace)

    async def _execute_single_agent(
        self,
        record: RunRecord,
        spec: NetworkSpec,
        agent: AgentSpec,
    ) -> Literal["continue", "paused", "stopped"]:
        try:
            resp = await self.gateway.complete(
                model=agent.model,
                agent_name=agent.name,
                system_prompt=agent.instructions,
                user_prompt=record.sanitized_prompt,
            )
            tracker = self._budgets[record.run_id]
            tracker.record_usage(
                agent.name, resp.tokens_used, resp.cost_usd, agent.token_budget
            )
        except BudgetExceededError as exc:
            record.status = "failed"
            record.error = str(exc)
            self.audit_log.append(
                run_id=record.run_id,
                event_type="BUDGET_EXCEEDED",
                actor=agent.name,
                payload={"error": str(exc)},
            )
            return "stopped"

        record.steps_executed += 1
        record.total_tokens = tracker.total_tokens
        record.total_cost_usd = tracker.total_cost_usd

        if not agent.tools:
            record.traces.append(
                StepTrace(
                    step_index=record.steps_executed,
                    agent_name=agent.name,
                    model=resp.model,
                    tokens_used=resp.tokens_used,
                    cost_usd=resp.cost_usd,
                    output_summary=resp.content,
                )
            )
            return "continue"

        tool_name = agent.tools[0]
        action = ProposedAction(
            run_id=record.run_id,
            agent_name=agent.name,
            tool_name=tool_name,
            arguments={"entity_ref": record.entity_ref, "environment": record.environment},
            environment=record.environment,
            risk_tier=agent.risk_tier,
            entity_ref=record.entity_ref,
        )
        injection_detected = bool(self._injection_flags.get(record.run_id))
        decision = await self.opa.evaluate_action(
            action,
            agent,
            kill_switch_active=False,
            prompt_injection_detected=injection_detected,
            autonomy_override=self._autonomy_overrides.get(record.run_id),
        )

        self.audit_log.append(
            run_id=record.run_id,
            event_type="OPA_DECISION",
            actor=agent.name,
            payload={
                "tool": tool_name,
                "verdict": decision.verdict,
                "reason": decision.reason,
                "autonomy_mode": decision.autonomy_mode,
            },
        )

        trace = StepTrace(
            step_index=record.steps_executed,
            agent_name=agent.name,
            model=resp.model,
            tokens_used=resp.tokens_used,
            cost_usd=resp.cost_usd,
            output_summary=resp.content,
            proposed_tools=[tool_name],
            decision=decision,
        )
        record.traces.append(trace)

        if decision.verdict == "deny":
            record.status = "failed"
            record.error = decision.reason
            return "stopped"

        if decision.verdict == "needs_approval":
            await self._request_human_approval(record, spec, agent, tool_name, action, decision)
            return "paused"

        await self._invoke_tool(record.run_id, agent.name, tool_name, action.arguments)
        return "continue"

    async def _request_human_approval(
        self,
        record: RunRecord,
        spec: NetworkSpec,
        agent: AgentSpec,
        tool_name: str,
        action: ProposedAction,
        decision: Any,
    ) -> None:
        req = await self.approvals.create_request(
            run_id=record.run_id,
            network_name=spec.name,
            agent_name=agent.name,
            tool_name=tool_name,
            arguments=action.arguments,
            required_role=decision.required_approver_role or "tech-leads",
            reason=decision.reason,
        )
        record.status = "waiting_approval"
        record.pending_approval_id = req.approval_id
        self._pending_tool_calls[record.run_id] = (agent.name, tool_name, action.arguments)
        self.audit_log.append(
            run_id=record.run_id,
            event_type="APPROVAL_REQUESTED",
            actor=agent.name,
            payload={"approval_id": req.approval_id, "tool": tool_name},
        )

    async def _invoke_tool(
        self,
        run_id: str,
        agent_name: str,
        tool_name: str,
        arguments: dict[str, Any],
        approval_id: str | None = None,
    ) -> dict[str, Any]:
        if self.tool_gateway is not None and not tool_name.startswith("code."):
            record = self.runs[run_id]
            result = await self.tool_gateway.call_tool(
                tool_name=tool_name,
                arguments=arguments,
                network=record.network_name,
                agent=agent_name,
                run_id=run_id,
                environment=record.environment,
                autonomy_mode=self._autonomy_overrides.get(run_id),
                prompt_injection=bool(self._injection_flags.get(run_id)),
                approval_id=approval_id,
            )
        else:
            result = await self.tools.invoke(tool_name, arguments)
        self.audit_log.append(
            run_id=run_id,
            event_type="TOOL_EXECUTED",
            actor=agent_name,
            payload={"tool": tool_name, "result": result},
        )
        return result

    async def resume_after_approval(
        self,
        approval_id: str,
        *,
        approved: bool,
        actor: str,
        note: str = "",
    ) -> RunRecord:
        req = self.approvals.decide(approval_id, approved=approved, actor=actor, note=note)
        record = self.runs[req.run_id]
        self.audit_log.append(
            run_id=record.run_id,
            event_type="APPROVAL_DECIDED",
            actor=actor,
            payload={"approval_id": approval_id, "approved": approved, "note": note},
        )
        record.pending_approval_id = None

        if not approved:
            record.status = "failed"
            record.error = f"Human approver rejected action '{req.tool_name}': {note}"
            return record

        pending = self._pending_tool_calls.pop(record.run_id, None)
        if pending:
            agent_name, tool_name, args = pending
            await self._invoke_tool(
                record.run_id, agent_name, tool_name, args, approval_id=approval_id
            )

        spec = self.networks[record.network_name]
        agent = spec.agent_map()[req.agent_name]
        downstream = agent.allowed_downstream_agents
        if not downstream or downstream[0] == "END":
            record.status = "completed"
            return record

        record.status = "running"
        return await self._drive_from_agent(record, spec, downstream[0])
