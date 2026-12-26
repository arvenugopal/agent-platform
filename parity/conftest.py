"""Parity tests: the Python and Rust implementations must give identical results.

These tests call both sides directly, so they don't depend on AP_CORE_BACKEND. They are
skipped when the Rust extension isn't installed (build it with `make rust-dev`).
"""

from __future__ import annotations

import pytest

core = pytest.importorskip("agent_platform_core")
