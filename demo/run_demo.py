from __future__ import annotations

import asyncio
import json

from fastapi.testclient import TestClient

from api.app import create_app
from evals.runner import run_eval_suite


async def _run_demo() -> None:
    app = create_app()
    client = TestClient(app)

    run_res = client.post(
        "/api/v1/runs",
        json={
            "network_name": "sdlc",
            "prompt": "Deliver OIDC audit webhook using API key AKIAIOSFODNN7EXAMPLE cleanly",
            "environment": "dev",
            "autonomy_override": "RUN",
        },
    )
    run_data = run_res.json()
    resumed = client.post(
        f"/api/v1/approvals/{run_data['pending_approval_id']}/decision",
        json={"approved": True, "actor": "lead-sam", "note": "Verified offline demo"},
    ).json()

    audit_verify = client.get("/api/v1/audit/verify").json()
    eval_report = await run_eval_suite()

    print(
        json.dumps(
            {
                "sdlc_run_id": resumed["run_id"],
                "sdlc_final_status": resumed["status"],
                "sanitized_prompt": resumed["sanitized_prompt"],
                "steps_executed": resumed["steps_executed"],
                "audit_chain_valid": audit_verify["valid"],
                "eval_overall_pass_rate": eval_report["overall_pass_rate"],
                "eval_gate_passed": eval_report["gate_passed"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    asyncio.run(_run_demo())
