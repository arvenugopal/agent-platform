from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import time
import uuid
from datetime import UTC, datetime
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)
ApprovalStatus = Literal["pending", "approved", "rejected"]

WEBHOOK_SIGNATURE_HEADER = "X-Agent-Platform-Signature"
WEBHOOK_TIMESTAMP_HEADER = "X-Agent-Platform-Timestamp"
WEBHOOK_SECRET_ENV = "APPROVAL_WEBHOOK_SECRET"
# Receivers should reject signatures older than this to bound replay.
WEBHOOK_SIGNATURE_TOLERANCE_SECONDS = 300


class ApprovalRequest(BaseModel):
    approval_id: str
    run_id: str
    network_name: str
    agent_name: str
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    required_role: str
    reason: str
    status: ApprovalStatus = "pending"
    decided_by: str | None = None
    decision_note: str | None = None
    created_at: str
    decided_at: str | None = None


class ApprovalService:
    """Manages human-in-the-loop approval interrupts and Slack/Teams notifications."""

    def __init__(
        self,
        webhook_url: str | None = None,
        webhook_secret: str | None = None,
    ) -> None:
        self.webhook_url = webhook_url
        # An explicit secret wins; otherwise fall back to the environment so
        # deployments can configure signing without code changes. An empty
        # explicit secret is a misconfiguration, not "send unsigned".
        if webhook_secret is not None and not webhook_secret.strip():
            raise ValueError("webhook_secret must not be empty")
        self.webhook_secret = webhook_secret or os.getenv(WEBHOOK_SECRET_ENV)
        self._items: dict[str, ApprovalRequest] = {}
        self.sent_webhooks: list[dict[str, Any]] = []

    @staticmethod
    def _signature(secret: str, timestamp: int, body: bytes) -> str:
        signed = f"{timestamp}.".encode() + body
        digest = hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
        return f"sha256={digest}"

    @classmethod
    def verify_webhook_signature(
        cls,
        secret: str,
        body: bytes,
        timestamp: str | int,
        signature: str,
        *,
        tolerance_seconds: int = WEBHOOK_SIGNATURE_TOLERANCE_SECONDS,
        now: float | None = None,
    ) -> bool:
        """Verify a signed approval webhook on the receiving side.

        ``body`` must be the exact request body bytes received. Returns
        ``False`` for a malformed/stale timestamp or a mismatched signature;
        the comparison itself is constant-time.
        """
        if not secret or not signature:
            return False
        try:
            ts = int(timestamp)
        except (TypeError, ValueError):
            return False
        current = time.time() if now is None else now
        if abs(current - ts) > tolerance_seconds:
            return False
        expected = cls._signature(secret, ts, body)
        return hmac.compare_digest(expected, signature.strip())

    async def create_request(
        self,
        *,
        run_id: str,
        network_name: str,
        agent_name: str,
        tool_name: str,
        arguments: dict[str, Any],
        required_role: str,
        reason: str,
    ) -> ApprovalRequest:
        req = ApprovalRequest(
            approval_id=str(uuid.uuid4()),
            run_id=run_id,
            network_name=network_name,
            agent_name=agent_name,
            tool_name=tool_name,
            arguments=arguments,
            required_role=required_role,
            reason=reason,
            status="pending",
            created_at=datetime.now(UTC).isoformat(),
        )
        self._items[req.approval_id] = req

        payload = {
            "text": (
                f"[agent-platform] Approval requested ({req.required_role}): "
                f"run={req.run_id} agent={req.agent_name} tool={req.tool_name}"
            ),
            "approval_id": req.approval_id,
        }
        self.sent_webhooks.append(payload)

        if self.webhook_url:
            # Serialise once and send those exact bytes, so the signature
            # covers precisely what the receiver gets.
            body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
            headers = {"Content-Type": "application/json"}
            if self.webhook_secret:
                timestamp = int(time.time())
                headers[WEBHOOK_TIMESTAMP_HEADER] = str(timestamp)
                headers[WEBHOOK_SIGNATURE_HEADER] = self._signature(
                    self.webhook_secret, timestamp, body
                )
            try:
                async with httpx.AsyncClient(timeout=2.0) as client:
                    await client.post(self.webhook_url, content=body, headers=headers)
            except Exception as exc:
                logger.warning("Approval webhook delivery skipped: %s", exc)
        return req

    def list_requests(self, status: ApprovalStatus | None = None) -> list[ApprovalRequest]:
        items = list(self._items.values())
        if status is not None:
            return [item for item in items if item.status == status]
        return items

    def get_request(self, approval_id: str) -> ApprovalRequest | None:
        return self._items.get(approval_id)

    def decide(
        self,
        approval_id: str,
        *,
        approved: bool,
        actor: str,
        note: str = "",
    ) -> ApprovalRequest:
        req = self._items.get(approval_id)
        if req is None:
            raise KeyError(f"Approval request '{approval_id}' not found")
        if req.status != "pending":
            raise ValueError(f"Approval request '{approval_id}' already decided ({req.status})")
        req.status = "approved" if approved else "rejected"
        req.decided_by = actor
        req.decision_note = note
        req.decided_at = datetime.now(UTC).isoformat()
        return req
