from __future__ import annotations

import itertools
import json
from pathlib import Path

import pytest

from safety._backend import REGO_POLICY_PATH
from safety.opa_engine import decide_python

core = pytest.importorskip("agent_platform_core")
GOLDEN = Path(__file__).parent / "golden" / "policy_decisions.json"

TOOLS = [
    "code.apply_patch",
    "github.get_repository",
    "kubernetes.delete_namespace",
    "cloud_control_plane.get_costs",
]


def all_cases() -> list[dict[str, object]]:
    cases = []
    for tool, allowed, risk, env, mode, kill, inj in itertools.product(
        TOOLS,
        [True, False],
        ["low", "medium", "critical"],
        ["sandbox", "dev", "stage", "prod"],
        ["CRAWL", "WALK", "RUN"],
        [False, True],
        [False, True],
    ):
        cases.append(
            {
                "agent_name": "coding",
                "tool_name": tool,
                "allowed_tools": [tool, "jira.get_issue"] if allowed else ["jira.get_issue"],
                "risk_tier": risk,
                "environment": env,
                "autonomy_mode": mode,
                "kill_switch_active": kill,
                "prompt_injection_detected": inj,
            }
        )
    return cases


def _args(case: dict[str, object]) -> tuple[object, ...]:
    return (
        case["agent_name"],
        case["tool_name"],
        case["allowed_tools"],
        case["risk_tier"],
        case["environment"],
        case["autonomy_mode"],
        case["kill_switch_active"],
        case["prompt_injection_detected"],
    )


def test_python_rust_and_rego_agree_on_every_combination() -> None:
    rego = core.RegoPolicy(str(REGO_POLICY_PATH))
    cases = all_cases()
    assert len(cases) == 1152
    for case in cases:
        expected = decide_python(**case).model_dump()  # type: ignore[arg-type]
        assert core.evaluate_policy(*_args(case)) == expected, case
        assert rego.evaluate(*_args(case)) == expected, case


def test_golden_decisions_still_hold() -> None:
    golden = json.loads(GOLDEN.read_text())
    for row in golden:
        assert core.evaluate_policy(*_args(row["input"])) == row["decision"], row["input"]
