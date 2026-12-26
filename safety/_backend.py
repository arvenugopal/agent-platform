"""Selects the Python or Rust implementation of the safety layer.

Set ``AP_CORE_BACKEND=rust`` to route the audit log, scrubber, prompt guard, policy
decision and budget tracker through the ``agent_platform_core`` extension built from
``rust/ap-core-py``. The default stays ``python`` until the parity suite has been green
on both backends; both paths keep the same public classes and functions.

``AP_POLICY_ENGINE=rego`` (Rust backend only) evaluates ``safety/policies/agent_actions.rego``
in-process instead of the native Rust rules. Both are tested to give the same decisions.
"""

from __future__ import annotations

import importlib
import os
from pathlib import Path
from types import ModuleType

BACKEND = os.getenv("AP_CORE_BACKEND", "python").strip().lower()
POLICY_ENGINE = os.getenv("AP_POLICY_ENGINE", "native").strip().lower()
REGO_POLICY_PATH = Path(__file__).parent / "policies" / "agent_actions.rego"

if BACKEND not in {"python", "rust"}:
    raise ValueError(f"AP_CORE_BACKEND must be 'python' or 'rust', got {BACKEND!r}")
if POLICY_ENGINE not in {"native", "rego"}:
    raise ValueError(f"AP_POLICY_ENGINE must be 'native' or 'rego', got {POLICY_ENGINE!r}")


def load_core() -> ModuleType:
    """Import the Rust extension, with a clear message when it hasn't been built."""
    try:
        return importlib.import_module("agent_platform_core")
    except ImportError as exc:  # pragma: no cover - depends on the build environment
        raise ImportError(
            "AP_CORE_BACKEND=rust needs the agent_platform_core extension. "
            "Build it with: pip install maturin && maturin develop --release "
            "-m rust/ap-core-py/Cargo.toml"
        ) from exc


core: ModuleType | None = load_core() if BACKEND == "rust" else None
