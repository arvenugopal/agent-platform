from __future__ import annotations

from evals.runner import run_eval_suite


async def test_eval_suite_meets_release_thresholds() -> None:
    report = await run_eval_suite()
    assert report["total_cases"] >= 7
    assert report["overall_pass_rate"] == 1.0
    assert report["audit_chain_valid"] is True
    assert report["gate_passed"] is True
    assert set(report["per_network"].keys()) == {"sdlc", "incident", "cost-optimiser"}


async def test_eval_gate_fails_when_threshold_unachievable() -> None:
    report = await run_eval_suite(min_override=1.01)
    assert report["gate_passed"] is False
