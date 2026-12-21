from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)
ApprovalStatus = Literal["pending", "approved", "rejected"]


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

    def __init__(self, webhook_url: str | None = None) -> None:
        self.webhook_url = webhook_url
        self._items: dict[str, ApprovalRequest] = {}
        self.sent_webhooks: list[dict[str, Any]] = []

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
            try:
                async with httpx.AsyncClient(timeout=2.0) as client:
                    await client.post(self.webhook_url, json=payload)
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
