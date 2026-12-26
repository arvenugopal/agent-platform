from __future__ import annotations

import json
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from safety.audit_log import GENESIS_HASH, AuditEntry, _compute_entry_hash

core = pytest.importorskip("agent_platform_core")

json_scalars = (
    st.none()
    | st.booleans()
    | st.integers(min_value=-(2**63), max_value=2**64 - 1)
    | st.floats(allow_nan=False, allow_infinity=False)
    | st.text()
)
json_values = st.recursive(
    json_scalars,
    lambda children: (
        st.lists(children, max_size=5) | st.dictionaries(st.text(max_size=12), children, max_size=5)
    ),
    max_leaves=25,
)


@settings(max_examples=5000, deadline=None)
@given(payload=st.dictionaries(st.text(max_size=12), json_values, max_size=6))
def test_payload_encoding_is_byte_identical(payload: dict[str, Any]) -> None:
    assert core.canonical_json(payload) == json.dumps(
        payload, sort_keys=True, separators=(",", ":")
    )


@settings(max_examples=500, deadline=None)
@given(
    events=st.lists(
        st.tuples(st.text(max_size=10), st.text(max_size=10), st.integers(0, 10**6)),
        min_size=1,
        max_size=20,
    )
)
def test_chains_built_on_either_side_verify_on_the_other(
    events: list[tuple[str, str, int]],
) -> None:
    prev = GENESIS_HASH
    entries = []
    for seq, (event_type, actor, n) in enumerate(events, start=1):
        payload = {"n": n, "actor": actor}
        ts = "2026-12-26T17:10:08.000123+00:00"
        payload_json, _, rust_hash = core.seal_entry(
            seq, "run-1", event_type, actor, payload, prev, ts
        )
        py_json = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        py_hash = _compute_entry_hash(
            seq=seq,
            run_id="run-1",
            event_type=event_type,
            actor=actor,
            payload_json=py_json,
            timestamp=ts,
            prev_hash=prev,
        )
        assert payload_json == py_json
        assert rust_hash == py_hash
        entries.append(
            AuditEntry(
                seq=seq,
                run_id="run-1",
                event_type=event_type,
                actor=actor,
                payload_json=payload_json,
                timestamp=ts,
                prev_hash=prev,
                entry_hash=rust_hash,
            )
        )
        prev = rust_hash
    assert core.verify_chain(entries) == (True, None)
    entries[len(entries) // 2].actor += "!"
    assert core.verify_chain(entries) == (False, len(entries) // 2 + 1)


def test_rust_timestamps_have_python_isoformat_shape() -> None:
    _, ts, _ = core.seal_entry(1, "r", "E", "a", {}, GENESIS_HASH)
    assert ts.endswith("+00:00")
    assert "T" in ts
