from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from safety._backend import core


class BudgetExceededError(RuntimeError):
    """Raised when an agent exceeds token_budget or a run exceeds run_budget_usd."""


@dataclass
class PythonBudgetTracker:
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


class RustBudgetTracker:
    """Same behaviour as ``PythonBudgetTracker``, with the limits checked in Rust."""

    def __init__(self, run_budget_usd: float) -> None:
        assert core is not None
        self._inner: Any = core.BudgetTracker(run_budget_usd)

    def record_usage(
        self,
        agent_name: str,
        tokens: int,
        cost_usd: float,
        agent_token_limit: int,
    ) -> None:
        assert core is not None
        try:
            self._inner.record_usage(agent_name, tokens, cost_usd, agent_token_limit)
        except core.BudgetExceeded as exc:
            raise BudgetExceededError(str(exc)) from None

    @property
    def run_budget_usd(self) -> float:
        return float(self._inner.run_budget_usd)

    @property
    def agent_tokens(self) -> dict[str, int]:
        return dict(self._inner.agent_tokens)

    @property
    def total_tokens(self) -> int:
        return int(self._inner.total_tokens)

    @property
    def total_cost_usd(self) -> float:
        return float(self._inner.total_cost_usd)


if TYPE_CHECKING:
    BudgetTracker = PythonBudgetTracker
elif core is not None:
    BudgetTracker = RustBudgetTracker
else:
    BudgetTracker = PythonBudgetTracker
