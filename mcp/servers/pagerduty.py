"""Offline incident triage fixtures. No credentials or outbound requests."""

from typing import Any

from mcp.base import McpServer, McpToolSpec

DEFAULT_SERVICE = "customer-onboarding-svc"
ON_CALL = {DEFAULT_SERVICE: "primary-onboarding", "payment-gateway": "primary-payments"}
INCIDENTS = (
    {
        "id": "INC-101",
        "service": DEFAULT_SERVICE,
        "created_at": "2026-08-01T10:00:00Z",
        "title": "Elevated database latency",
        "status": "resolved",
    },
    {
        "id": "INC-102",
        "service": "payment-gateway",
        "created_at": "2026-08-01T11:00:00Z",
        "title": "Payment timeouts",
        "status": "acknowledged",
    },
    {
        "id": "INC-103",
        "service": DEFAULT_SERVICE,
        "created_at": "2026-08-01T12:00:00Z",
        "title": "High HTTP 5xx rate",
        "status": "triggered",
    },
)
MAX_RESULTS = 20
DEFAULT_LIMIT = 5


def _service(args: dict[str, Any]) -> str:
    if "service" in args:
        service = args["service"]
        return service.strip() if isinstance(service, str) else ""
    ref = args.get("entity_ref", DEFAULT_SERVICE)
    return ref.rsplit("/", 1)[-1].strip() if isinstance(ref, str) else ""


def create_pagerduty_mcp() -> McpServer:
    server = McpServer("pagerduty", "Read-only synthetic on-call and incident history")

    async def get_oncall_engineer(args: dict[str, Any]) -> dict[str, Any]:
        service = _service(args)
        if not service:
            return {"error": "Expected a nonempty service name"}
        return {"service": service, "engineer": ON_CALL.get(service)}

    async def list_recent_incidents(args: dict[str, Any]) -> dict[str, Any]:
        service = _service(args)
        if not service:
            return {"error": "Expected a nonempty service name"}
        limit = args.get("limit", DEFAULT_LIMIT)
        if type(limit) is not int or not 1 <= limit <= MAX_RESULTS:
            return {"error": f"limit must be an integer from 1 to {MAX_RESULTS}"}
        matches = (item for item in INCIDENTS if item["service"] == service)
        latest = sorted(matches, key=lambda item: item["created_at"], reverse=True)
        return {"service": service, "incidents": [dict(item) for item in latest[:limit]]}

    scope = {
        "service": {"type": "string", "minLength": 1, "description": "Overrides entity_ref"},
        "entity_ref": {"type": "string", "description": "Component reference for the service"},
    }
    limit_schema = {
        "type": "integer",
        "minimum": 1,
        "maximum": MAX_RESULTS,
        "default": DEFAULT_LIMIT,
    }
    server.register_tool(
        McpToolSpec(
            "pagerduty.get_oncall_engineer",
            "Find the service's on-call engineer",
            True,
            {"type": "object", "properties": scope},
            get_oncall_engineer,
        )
    )
    server.register_tool(
        McpToolSpec(
            "pagerduty.list_recent_incidents",
            "List service incidents newest first",
            True,
            {"type": "object", "properties": {**scope, "limit": limit_schema}},
            list_recent_incidents,
        )
    )
    return server
