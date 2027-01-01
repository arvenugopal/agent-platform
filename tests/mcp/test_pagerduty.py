from typing import Any

import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from core.network_loader import load_all_networks
from mcp.catalog import build_mcp_catalog
from safety.opa_engine import is_read_only_tool
from tools.registry import ToolRegistry

ONCALL = "pagerduty.get_oncall_engineer"
RECENT = "pagerduty.list_recent_incidents"


def call(client: TestClient, name: str, **args: Any) -> dict[str, Any]:
    response = client.post(
        "/mcp/pagerduty",
        json={
            "jsonrpc": "2.0",
            "id": 18,
            "method": "tools/call",
            "params": {"name": name, "arguments": args},
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["id"] == 18
    return payload["result"]["content"][0]["json"]


def test_triage_tools_and_read_only_policy() -> None:
    specs = build_mcp_catalog()["pagerduty"].tool_specs()
    assert {spec["name"] for spec in specs} == {ONCALL, RECENT}
    tools = load_all_networks()["incident"].agent_map()["triage"].tools
    for spec in specs:
        assert spec["readOnly"] and is_read_only_tool(spec["name"])
        assert spec["name"] in tools
        assert "service" in spec["inputSchema"]["properties"]
    assert not is_read_only_tool("pagerduty.acknowledge_incident")


def test_service_scope_and_newest_first() -> None:
    with TestClient(create_app()) as client:
        owner = call(client, ONCALL)
        assert owner["engineer"] == "primary-onboarding"
        incidents = call(client, RECENT)["incidents"]
        assert len(incidents) == 2
        assert incidents[0]["created_at"] > incidents[1]["created_at"]
        assert call(client, RECENT, limit=1)["incidents"] == incidents[:1]
        assert call(client, ONCALL, service="unknown")["engineer"] is None
        assert call(client, RECENT, service="unknown")["incidents"] == []


async def test_registry_uses_component_reference() -> None:
    registry = ToolRegistry()
    build_mcp_catalog(registry)
    args = {"entity_ref": "component:default/payment-gateway"}
    assert (await registry.invoke(ONCALL, args))["engineer"] == "primary-payments"
    result = await registry.invoke(RECENT, args)
    assert [item["id"] for item in result["incidents"]] == ["INC-102"]


@pytest.mark.parametrize(
    "args",
    [
        {"limit": 0},
        {"limit": 21},
        {"limit": True},
        {"limit": "1"},
        {"service": []},
        {"service": " "},
    ],
)
def test_invalid_query(args: dict[str, Any]) -> None:
    with TestClient(create_app()) as client:
        assert "error" in call(client, RECENT, **args)
