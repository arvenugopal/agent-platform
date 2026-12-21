from __future__ import annotations

from pathlib import Path

import pytest

from core.network_loader import NetworkValidationError, load_all_networks, validate_network_spec

ROOT = Path(__file__).resolve().parents[2]


def test_required_governance_docs_and_adrs_exist() -> None:
    expected = [
        "LICENSE",
        "CONTRIBUTING.md",
        "CODE_OF_CONDUCT.md",
        "SECURITY.md",
        "PLAN.md",
        "docs/ARCHITECTURE.md",
        "docs/threat-model.md",
        "docs/good-first-issues.md",
        "docs/adr/ADR-001-langgraph-orchestration.md",
        "docs/adr/ADR-002-yaml-network-format.md",
        "docs/adr/ADR-003-opa-policy-enforcement.md",
        "docs/adr/ADR-004-hash-chained-audit-log.md",
    ]
    for rel in expected:
        assert (ROOT / rel).exists(), f"Missing deliverable: {rel}"

    arch = (ROOT / "docs/ARCHITECTURE.md").read_text(encoding="utf-8")
    for heading in (
        "What it is:",
        "Problem it solves:",
        "Who uses it:",
        "What it does:",
        "Outcomes to measure:",
        "Out of scope:",
    ):
        assert heading in arch


def test_all_three_yaml_networks_load_and_validate() -> None:
    networks = load_all_networks(ROOT / "networks")
    assert set(networks.keys()) == {"sdlc", "incident", "cost-optimiser"}
    assert "verifier" in networks["sdlc"].agent_map()
    assert networks["incident"].agent_map()["triage"].parallel_branches == [
        "log_search",
        "change_correlation",
    ]


def test_network_loader_rejects_unknown_downstream_reference() -> None:
    with pytest.raises(NetworkValidationError):
        validate_network_spec(
            {
                "name": "bad-net",
                "description": "Invalid graph edge",
                "entrypoint": "starter",
                "agents": [
                    {
                        "name": "starter",
                        "role": "Starter agent",
                        "instructions": "Tries to route to nonexistent target.",
                        "allowed_downstream_agents": ["does_not_exist"],
                    }
                ],
            }
        )
