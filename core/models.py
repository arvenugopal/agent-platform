from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

RiskTier = Literal["low", "medium", "critical"]
RunStatus = Literal[
    "pending",
    "running",
    "waiting_approval",
    "completed",
    "failed",
    "killed",
]
PolicyVerdict = Literal["allow", "needs_approval", "deny"]


class AgentSpec(BaseModel):
    """Schema for a single specialist agent inside a YAML agent network."""

    name: str = Field(min_length=2, pattern=r"^[a-z0-9_-]+$")
    role: str = Field(min_length=3)
    instructions: str = Field(min_length=10)
    model: str = Field(default="agent-default")
    tools: list[str] = Field(default_factory=list)
    allowed_downstream_agents: list[str] = Field(default_factory=list)
    parallel_branches: list[str] = Field(default_factory=list)
    max_steps: int = Field(default=6, ge=1, le=50)
    token_budget: int = Field(default=4000, ge=100, le=200000)
    risk_tier: RiskTier = "medium"
    requires_sandbox: bool = False


class NetworkSpec(BaseModel):
    """Top-level schema for YAML-defined agent workflows under networks/*.yaml."""

    name: str = Field(min_length=2, pattern=r"^[a-z0-9_-]+$")
    version: str = Field(default="1.0.0")
    description: str = Field(min_length=5)
    entrypoint: str = Field(min_length=2)
    max_run_steps: int = Field(default=24, ge=1, le=200)
    run_budget_usd: float = Field(default=2.5, gt=0.0, le=100.0)
    expose_as_mcp: bool = True
    agents: list[AgentSpec] = Field(min_length=1)

    def agent_map(self) -> dict[str, AgentSpec]:
        return {agent.name: agent for agent in self.agents}


class ProposedAction(BaseModel):
    """Action proposed by an agent before OPA policy verification and MCP execution."""

    run_id: str
    agent_name: str
    tool_name: str
    arguments: dict[str, object] = Field(default_factory=dict)
    environment: Literal["sandbox", "dev", "stage", "prod"] = "dev"
    risk_tier: RiskTier
    entity_ref: str = "component:default/customer-onboarding-svc"


class PolicyDecision(BaseModel):
    """Deterministic OPA policy decision returned prior to execution."""

    verdict: PolicyVerdict
    reason: str
    autonomy_mode: Literal["CRAWL", "WALK", "RUN"] = "WALK"
    required_approver_role: str | None = None


class StepTrace(BaseModel):
    """Execution record emitted after each LangGraph node transition."""

    step_index: int
    agent_name: str
    model: str
    tokens_used: int
    cost_usd: float
    output_summary: str
    proposed_tools: list[str] = Field(default_factory=list)
    decision: PolicyDecision | None = None


class RunRecord(BaseModel):
    """Checkpointed state of an agent network execution."""

    run_id: str
    network_name: str
    entity_ref: str
    environment: Literal["sandbox", "dev", "stage", "prod"]
    status: RunStatus
    current_agent: str
    steps_executed: int = 0
    total_tokens: int = 0
    total_cost_usd: float = 0.0
    sanitized_prompt: str
    traces: list[StepTrace] = Field(default_factory=list)
    pending_approval_id: str | None = None
    feedback_notes: list[str] = Field(default_factory=list)
    error: str | None = None
