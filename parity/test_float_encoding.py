"""Floats are where JSON encoders most often disagree, so they get their own sweep:
random bit patterns, every power of two (where the rounding interval is lopsided),
and short decimals like money amounts."""

from __future__ import annotations

import json
import random
import struct

import pytest

core = pytest.importorskip("agent_platform_core")


def _floats() -> list[float]:
    rng = random.Random(20261226)
    out: list[float] = []
    while len(out) < 200_000:
        f = struct.unpack("<d", struct.pack("<Q", rng.getrandbits(64)))[0]
        if f == f and abs(f) != float("inf"):
            out.append(f)
    for exp in range(-1074, 1024):
        out.extend((2.0**exp, -(2.0**exp)))
    out.extend(round(rng.uniform(-1e6, 1e6), rng.randint(0, 8)) for _ in range(50_000))
    return out


def test_float_encoding_matches_python_repr() -> None:
    values = _floats()
    mismatches = [f for f in values if core.canonical_json([f]) != json.dumps([f])]
    assert mismatches == [], f"{len(mismatches)} of {len(values)} differ, first: {mismatches[:3]}"
