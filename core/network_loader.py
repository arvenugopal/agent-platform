from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from core.models import NetworkSpec


class NetworkValidationError(ValueError):
    """Raised when a YAML network definition fails schema or graph integrity checks."""


def validate_network_spec(raw_data: dict[str, Any]) -> NetworkSpec:
    """Parse and validate graph references, unique agent names, and delegation allow-lists."""
    spec = NetworkSpec.model_validate(raw_data)

    seen_names: set[str] = set()
    for agent in spec.agents:
        if agent.name in seen_names:
            raise NetworkValidationError(
                f"Duplicate agent name '{agent.name}' in network '{spec.name}'"
            )
        seen_names.add(agent.name)

    if spec.entrypoint not in seen_names:
        raise NetworkValidationError(
            f"Entrypoint '{spec.entrypoint}' is not declared in network '{spec.name}'"
        )

    for agent in spec.agents:
        for downstream in agent.allowed_downstream_agents:
            if downstream != "END" and downstream not in seen_names:
                raise NetworkValidationError(
                    f"Agent '{agent.name}' references undeclared downstream '{downstream}'"
                )
        for parallel_target in agent.parallel_branches:
            if parallel_target not in seen_names:
                raise NetworkValidationError(
                    f"Agent '{agent.name}' references undeclared branch '{parallel_target}'"
                )
        if agent.max_steps > spec.max_run_steps:
            raise NetworkValidationError(
                f"Agent '{agent.name}' max_steps ({agent.max_steps}) exceeds "
                f"network max_run_steps ({spec.max_run_steps})"
            )

    return spec


def load_network_file(path: Path) -> NetworkSpec:
    """Load and validate a single YAML network file from disk."""
    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    if not isinstance(data, dict):
        raise NetworkValidationError(f"Network YAML '{path}' must decode to a mapping")
    return validate_network_spec(data)


def load_all_networks(networks_dir: Path | None = None) -> dict[str, NetworkSpec]:
    """Load every YAML network specification from networks/."""
    target_dir = networks_dir or (Path(__file__).resolve().parent.parent / "networks")
    loaded: dict[str, NetworkSpec] = {}
    for file_path in sorted(target_dir.glob("*.yaml")):
        spec = load_network_file(file_path)
        loaded[spec.name] = spec
    return loaded
