"""HMAC signing of outbound Slack/Teams approval webhooks (#9)."""

from __future__ import annotations

import hashlib
import hmac
import json
import time

import pytest

from safety import approvals
from safety.approvals import (
    WEBHOOK_SIGNATURE_HEADER,
    WEBHOOK_TIMESTAMP_HEADER,
    ApprovalService,
)


class _FakeResponse:
    status_code = 200


def _capture(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    calls: list[dict] = []

    class _FakeClient:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        async def __aenter__(self) -> _FakeClient:
            return self

        async def __aexit__(self, *args: object) -> None:
            return None

        async def post(self, url: str, **kwargs: object) -> _FakeResponse:
            calls.append({"url": url, **kwargs})
            return _FakeResponse()

    monkeypatch.setattr(approvals.httpx, "AsyncClient", _FakeClient)
    return calls


async def _create(service: ApprovalService) -> None:
    await service.create_request(
        run_id="run-1",
        network_name="net",
        agent_name="agent",
        tool_name="deploy",
        arguments={},
        required_role="approver",
        reason="prod change",
    )


async def test_webhook_is_signed_when_secret_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _capture(monkeypatch)
    service = ApprovalService("https://hooks.example.com/x", webhook_secret="s3cret")
    await _create(service)

    assert len(calls) == 1
    body: bytes = calls[0]["content"]
    headers: dict[str, str] = calls[0]["headers"]
    # The signed bytes are exactly the JSON payload that was sent.
    assert json.loads(body)["approval_id"] == service.sent_webhooks[0]["approval_id"]
    timestamp = headers[WEBHOOK_TIMESTAMP_HEADER]
    expected = "sha256=" + hmac.new(
        b"s3cret", f"{timestamp}.".encode() + body, hashlib.sha256
    ).hexdigest()
    assert headers[WEBHOOK_SIGNATURE_HEADER] == expected
    assert ApprovalService.verify_webhook_signature(
        "s3cret", body, timestamp, headers[WEBHOOK_SIGNATURE_HEADER]
    )


async def test_webhook_unsigned_without_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APPROVAL_WEBHOOK_SECRET", raising=False)
    calls = _capture(monkeypatch)
    await _create(ApprovalService("https://hooks.example.com/x"))

    headers: dict[str, str] = calls[0]["headers"]
    assert WEBHOOK_SIGNATURE_HEADER not in headers
    assert WEBHOOK_TIMESTAMP_HEADER not in headers
    assert json.loads(calls[0]["content"])["text"].startswith("[agent-platform]")


async def test_secret_falls_back_to_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APPROVAL_WEBHOOK_SECRET", "env-secret")
    calls = _capture(monkeypatch)
    await _create(ApprovalService("https://hooks.example.com/x"))

    headers: dict[str, str] = calls[0]["headers"]
    assert ApprovalService.verify_webhook_signature(
        "env-secret",
        calls[0]["content"],
        headers[WEBHOOK_TIMESTAMP_HEADER],
        headers[WEBHOOK_SIGNATURE_HEADER],
    )


def test_empty_explicit_secret_is_rejected() -> None:
    with pytest.raises(ValueError, match="must not be empty"):
        ApprovalService("https://hooks.example.com/x", webhook_secret="")


def test_verify_rejects_tampering_wrong_secret_and_stale_timestamp() -> None:
    body = b'{"approval_id":"a1"}'
    now = int(time.time())
    signature = ApprovalService._signature("s3cret", now, body)

    assert ApprovalService.verify_webhook_signature("s3cret", body, now, signature)
    assert not ApprovalService.verify_webhook_signature("s3cret", body + b" ", now, signature)
    assert not ApprovalService.verify_webhook_signature("wrong", body, now, signature)
    assert not ApprovalService.verify_webhook_signature(
        "s3cret", body, now - 3600, ApprovalService._signature("s3cret", now - 3600, body)
    )
    assert not ApprovalService.verify_webhook_signature("s3cret", body, "not-a-time", signature)
    assert not ApprovalService.verify_webhook_signature("", body, now, signature)
