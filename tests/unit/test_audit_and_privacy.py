from __future__ import annotations

from safety.audit_log import HashChainedAuditLog
from safety.privacy import PrivateDataChannel


def test_private_data_channel_strips_secrets_and_pii() -> None:
    channel = PrivateDataChannel()
    raw = (
        "Deploy using key AKIAIOSFODNN7EXAMPLE for dev-alex@example.org "
        "postgres://admin:SuperSecretPass9@db:5432/app"
    )
    scrubbed, tokens = channel.scrub_for_prompt(raw)
    assert "AKIAIOSFODNN7EXAMPLE" not in scrubbed
    assert "dev-alex@example.org" not in scrubbed
    assert "SuperSecretPass9" not in scrubbed
    assert len(tokens) == 3
    assert channel.resolve_token(tokens[0]) == "AKIAIOSFODNN7EXAMPLE"


def test_hash_chained_audit_log_detects_tampering() -> None:
    log = HashChainedAuditLog()
    log.append(run_id="r1", event_type="RUN_STARTED", actor="orchestrator", payload={"step": 1})
    log.append(run_id="r1", event_type="OPA_DECISION", actor="coding", payload={"verdict": "allow"})

    valid, bad_seq = log.verify_chain()
    assert valid is True
    assert bad_seq is None

    # Simulate tampering with entry #1 payload
    log._entries[0].payload_json = '{"step":999}'
    valid_after, failed_seq = log.verify_chain()
    assert valid_after is False
    assert failed_seq == 1
