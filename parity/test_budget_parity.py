from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from safety.budgets import BudgetExceededError, PythonBudgetTracker

core = pytest.importorskip("agent_platform_core")

usage = st.tuples(
    st.sampled_from(["intent", "coding", "qa", "release"]),
    st.integers(0, 3000),
    st.floats(min_value=0, max_value=0.5, allow_nan=False),
    st.sampled_from([1000, 4000, 8000]),
)


@settings(max_examples=1000, deadline=None)
@given(budget=st.floats(min_value=0.01, max_value=5.0), calls=st.lists(usage, max_size=30))
def test_budget_tracking_matches_python(
    budget: float, calls: list[tuple[str, int, float, int]]
) -> None:
    py = PythonBudgetTracker(run_budget_usd=budget)
    rs = core.BudgetTracker(budget)
    for agent, tokens, cost, limit in calls:
        py_err = rs_err = None
        try:
            py.record_usage(agent, tokens, cost, limit)
        except BudgetExceededError as exc:
            py_err = str(exc)
        try:
            rs.record_usage(agent, tokens, cost, limit)
        except core.BudgetExceeded as exc:
            rs_err = str(exc)
        assert rs_err == py_err
        assert rs.total_tokens == py.total_tokens
        assert rs.total_cost_usd == py.total_cost_usd
        assert dict(rs.agent_tokens) == py.agent_tokens
