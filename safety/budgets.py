from __future__ import annotations

from dataclasses import dataclass, field


class BudgetExceededError(RuntimeError):
    """Raised when an agent exceeds token_budget or a run exceeds run_budget_usd."""


@dataclass
class BudgetTracker:
    """Tracks per-agent token consumption and per-run USD limits."""

    run_budget_usd: float
    agent_tokens: dict[str, int] = field(default_factory=dict)
    total_tokens: int = 0
    total_cost_usd: float = 0.0

    def record_usage(
        self,
        agent_name: str,
        tokens: int,
        cost_usd: float,
        agent_token_limit: int,
    ) -> None:
        next_agent_tokens = self.agent_tokens.get(agent_name, 0) + tokens
        if next_agent_tokens > agent_token_limit:
            raise BudgetExceededError(
                f"Agent '{agent_name}' token budget exceeded: "
                f"{next_agent_tokens} > {agent_token_limit}"
            )

        next_cost = self.total_cost_usd + cost_usd
        if next_cost > self.run_budget_usd:
            raise BudgetExceededError(
                f"Run cost budget exceeded: ${next_cost:.4f} > ${self.run_budget_usd:.4f}"
            )

        self.agent_tokens[agent_name] = next_agent_tokens
        self.total_tokens += tokens
        self.total_cost_usd = round(next_cost, 6)
