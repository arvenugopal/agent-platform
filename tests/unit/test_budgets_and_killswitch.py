from __future__ import annotations

import pytest

from safety.budgets import BudgetExceededError, BudgetTracker
from safety.kill_switch import KillSwitchRegistry


def test_budget_tracker_enforces_token_and_usd_caps() -> None:
    tracker = BudgetTracker(run_budget_usd=0.05)
    tracker.record_usage("coding", tokens=500, cost_usd=0.02, agent_token_limit=1000)

    with pytest.raises(BudgetExceededError):
        tracker.record_usage("coding", tokens=600, cost_usd=0.01, agent_token_limit=1000)

    with pytest.raises(BudgetExceededError):
        tracker.record_usage("qa", tokens=100, cost_usd=0.04, agent_token_limit=1000)


def test_kill_switch_global_and_per_run() -> None:
    ks = KillSwitchRegistry()
    assert ks.is_killed("r1")[0] is False

    ks.set_run("r1", True, "Loop detected")
    assert ks.is_killed("r1") == (True, "Loop detected")
    assert ks.is_killed("r2")[0] is False

    ks.set_global(True, "Maintenance")
    assert ks.is_killed("r2") == (True, "Maintenance")
