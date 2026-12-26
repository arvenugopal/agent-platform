from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel

from safety._backend import core

GENESIS_HASH = "0" * 64


class AuditEntry(BaseModel):
    seq: int
    run_id: str
    event_type: str
    actor: str
    payload_json: str
    timestamp: str
    prev_hash: str
    entry_hash: str


def _compute_entry_hash(
    *,
    seq: int,
    run_id: str,
    event_type: str,
    actor: str,
    payload_json: str,
    timestamp: str,
    prev_hash: str,
) -> str:
    raw = f"{prev_hash}|{seq}|{run_id}|{event_type}|{actor}|{payload_json}|{timestamp}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class HashChainedAuditLog:
    """Append-only SHA-256 hash-chained audit ledger with integrity verification.

    With ``AP_CORE_BACKEND=rust`` the payload encoding, hashing and chain verification run
    in Rust (``rust/ap-audit``); entries, hashes and the public API are identical.
    """

    def __init__(self) -> None:
        self._entries: list[AuditEntry] = []

    def append(
        self,
        *,
        run_id: str,
        event_type: str,
        actor: str,
        payload: dict[str, Any],
    ) -> AuditEntry:
        seq = len(self._entries) + 1
        prev_hash = self._entries[-1].entry_hash if self._entries else GENESIS_HASH
        if core is not None:
            payload_json, timestamp, entry_hash = core.seal_entry(
                seq, run_id, event_type, actor, payload, prev_hash
            )
        else:
            payload_json = json.dumps(payload, sort_keys=True, separators=(",", ":"))
            timestamp = datetime.now(UTC).isoformat()
            entry_hash = _compute_entry_hash(
                seq=seq,
                run_id=run_id,
                event_type=event_type,
                actor=actor,
                payload_json=payload_json,
                timestamp=timestamp,
                prev_hash=prev_hash,
            )
        entry = AuditEntry(
            seq=seq,
            run_id=run_id,
            event_type=event_type,
            actor=actor,
            payload_json=payload_json,
            timestamp=timestamp,
            prev_hash=prev_hash,
            entry_hash=entry_hash,
        )
        self._entries.append(entry)
        return entry

    def entries(self, run_id: str | None = None) -> list[AuditEntry]:
        if run_id is None:
            return list(self._entries)
        return [e for e in self._entries if e.run_id == run_id]

    def verify_chain(self) -> tuple[bool, int | None]:
        if core is not None:
            valid, seq = core.verify_chain(self._entries)
            return bool(valid), seq
        expected_prev = GENESIS_HASH
        for entry in self._entries:
            if entry.prev_hash != expected_prev:
                return False, entry.seq
            recomputed = _compute_entry_hash(
                seq=entry.seq,
                run_id=entry.run_id,
                event_type=entry.event_type,
                actor=entry.actor,
                payload_json=entry.payload_json,
                timestamp=entry.timestamp,
                prev_hash=entry.prev_hash,
            )
            if recomputed != entry.entry_hash:
                return False, entry.seq
            expected_prev = entry.entry_hash
        return True, None
