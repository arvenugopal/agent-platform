from __future__ import annotations

from fastapi.testclient import TestClient

from api.app import create_app


def test_all_mcp_servers_plus_network_endpoint_contract() -> None:
    app = create_app()
    client = TestClient(app)

    expected_servers = {
        "github",
        "jira",
        "pagerduty",
        "kubernetes",
        "aws",
        "azure",
        "gcp",
        "observability",
        "cloud-control-plane",
    }

    health = client.get("/healthz")
    assert health.status_code == 200
    assert set(health.json()["mcp_servers"]) == expected_servers

    for server_name in expected_servers:
        init_res = client.post(
            f"/mcp/{server_name}",
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
        )
        assert init_res.status_code == 200
        assert init_res.json()["result"]["protocolVersion"] == "2024-11-05"

        list_res = client.post(
            f"/mcp/{server_name}",
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        )
        tools = list_res.json()["result"]["tools"]
        assert len(tools) >= 2

        first_tool = tools[0]["name"]
        call_res = client.post(
            f"/mcp/{server_name}",
            json={
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": first_tool, "arguments": {}},
            },
        )
        assert call_res.status_code == 200
        assert "content" in call_res.json()["result"]

    net_list = client.post(
        "/mcp/networks",
        json={"jsonrpc": "2.0", "id": 4, "method": "tools/list"},
    )
    names = {t["name"] for t in net_list.json()["result"]["tools"]}
    assert names == {"network.sdlc", "network.incident", "network.cost-optimiser"}


def test_fastapi_run_approval_stream_audit_and_ui() -> None:
    app = create_app()
    client = TestClient(app)

    ui = client.get("/")
    assert ui.status_code == 200
    assert "Human Approvals Inbox" in ui.text

    run_res = client.post(
        "/api/v1/runs",
        json={
            "network_name": "cost-optimiser",
            "prompt": "Find idle Azure disks and propose right-sizing PR",
            "environment": "dev",
            "autonomy_override": "WALK",
        },
    )
    assert run_res.status_code == 201
    run_data = run_res.json()
    assert run_data["status"] == "waiting_approval"
    approval_id = run_data["pending_approval_id"]

    stream = client.get(f"/api/v1/runs/{run_data['run_id']}/stream")
    assert stream.status_code == 200
    assert "cost_reader" in stream.text

    decide = client.post(
        f"/api/v1/approvals/{approval_id}/decision",
        json={"approved": True, "actor": "user:default/lead-sam", "note": "LGTM"},
    )
    assert decide.status_code == 200
    assert decide.json()["status"] == "completed"

    verify = client.get("/api/v1/audit/verify")
    assert verify.status_code == 200
    assert verify.json() == {"valid": True, "first_corrupted_seq": None}
