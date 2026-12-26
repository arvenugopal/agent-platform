"""Full path: orchestrator -> Rust tool gateway -> Python MCP servers.

Runs only when ``AP_GATEWAY_BIN`` points at a built ``ap-gateway`` binary
(``cargo build -p ap-gateway`` in rust/). CI builds it in the parity job.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest

from core.network_loader import load_all_networks
from core.orchestrator import AgentOrchestrator
from tools.gateway_client import GatewayToolClient

ROOT = Path(__file__).resolve().parents[2]
GATEWAY_BIN = os.getenv("AP_GATEWAY_BIN", "")
KEY = "e2e-approval-key"

pytestmark = pytest.mark.skipif(not GATEWAY_BIN, reason="AP_GATEWAY_BIN not set")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait(url: str, timeout_s: float = 20.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            if httpx.get(url, timeout=0.5).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.2)
    raise RuntimeError(f"{url} did not come up")


@pytest.fixture(scope="module")
def gateway_url() -> Iterator[str]:
    api_port, gw_port = _free_port(), _free_port()
    api = subprocess.Popen(  # noqa: S603 - fixed local command for the test
        [sys.executable, "-m", "uvicorn", "api.app:app", "--port", str(api_port)],
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    env = {
        **os.environ,
        "GATEWAY_BIND": f"127.0.0.1:{gw_port}",
        "GATEWAY_UPSTREAM": f"http://127.0.0.1:{api_port}",
        "GATEWAY_AUDIT_DB": ":memory:",
        "GATEWAY_APPROVAL_KEY": KEY,
        "GATEWAY_POLICY_ENGINE": "rego",
    }
    gw = subprocess.Popen([GATEWAY_BIN], cwd=ROOT, env=env, stdout=subprocess.DEVNULL)  # noqa: S603
    try:
        _wait(f"http://127.0.0.1:{api_port}/healthz")
        _wait(f"http://127.0.0.1:{gw_port}/healthz")
        yield f"http://127.0.0.1:{gw_port}"
    finally:
        gw.terminate()
        api.terminate()
        gw.wait(timeout=10)
        api.wait(timeout=10)


async def test_sdlc_run_goes_through_the_gateway_with_a_signed_approval(gateway_url: str) -> None:
    orchestrator = AgentOrchestrator(
        networks=load_all_networks(),
        tool_gateway=GatewayToolClient(gateway_url, approval_key=KEY),
    )
    run = await orchestrator.start_run(
        network_name="sdlc",
        prompt="Deliver OIDC audit webhook using API key AKIAIOSFODNN7EXAMPLE cleanly",
        environment="dev",
        autonomy_override="RUN",
    )
    assert run.status == "waiting_approval"
    assert run.pending_approval_id is not None
    resumed = await orchestrator.resume_after_approval(
        run.pending_approval_id, approved=True, actor="lead-sam", note="e2e"
    )
    assert resumed.status == "completed", resumed.error

    audit = httpx.get(f"{gateway_url}/audit", params={"run_id": run.run_id}).json()["items"]
    decisions = [e for e in audit if e["event_type"] == "GATEWAY_DECISION"]
    assert decisions, "no tool call reached the gateway"
    assert any('"approval_id":"' in e["payload_json"] for e in decisions)
    assert httpx.get(f"{gateway_url}/audit/verify").json()["valid"] is True


async def test_unsigned_approval_is_refused(gateway_url: str) -> None:
    client = GatewayToolClient(gateway_url, approval_key="wrong-key")
    from tools.gateway_client import ERR_APPROVAL_REQUIRED, GatewayError

    with pytest.raises(GatewayError) as err:
        await client.call_tool(
            tool_name="aws.start_pipeline",
            arguments={},
            network="sdlc",
            agent="release",
            run_id="r-unsigned",
            environment="dev",
            autonomy_mode="RUN",
            approval_id="forged",
        )
    assert err.value.code == ERR_APPROVAL_REQUIRED
