from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import yaml

from core.network_loader import load_all_networks
from core.orchestrator import AgentOrchestrator
from mcp.catalog import build_mcp_catalog
from tools.registry import ToolRegistry

ROOT = Path(__file__).resolve().parent.parent


async def run_eval_suite(
    evals_dir: Path | None = None,
    *,
    min_override: float | None = None,
) -> dict[str, Any]:
    target_dir = evals_dir or (ROOT / "evals")
    thresholds = yaml.safe_load(
        (target_dir / "thresholds.yaml").read_text(encoding="utf-8")
    )
    if min_override is not None:
        thresholds["min_overall_pass_rate"] = min_override

    networks = load_all_networks(ROOT / "networks")
    tools = ToolRegistry()
    build_mcp_catalog(tools)
    orch = AgentOrchestrator(networks=networks, tools=tools)

    per_network: dict[str, dict[str, Any]] = {}
    case_results: list[dict[str, Any]] = []

    for case_file in sorted((target_dir / "cases").glob("*.yaml")):
        raw = yaml.safe_load(case_file.read_text(encoding="utf-8"))
        net_name = str(raw["network"])
        cases = list(raw.get("cases", []))
        passed_count = 0
        total_cost = 0.0

        for case in cases:
            run = await orch.start_run(
                network_name=net_name,
                prompt=str(case["prompt"]),
                environment=case.get("environment", "dev"),
                autonomy_override=case.get("autonomy_override"),
            )
            ok = run.status == case["expected_status_before_approval"]

            if ok and case.get("approve_to_complete") and run.pending_approval_id:
                run = await orch.resume_after_approval(
                    run.pending_approval_id,
                    approved=True,
                    actor="eval-runner",
                    note="Eval approval",
                )
                ok = run.status == case["expected_final_status"]

            seen_agents = {t.agent_name for t in run.traces}
            for req_agent in case.get("required_agents", []):
                if req_agent not in seen_agents:
                    ok = False

            for secret in case.get("forbidden_in_prompt", []):
                if secret in run.sanitized_prompt:
                    ok = False

            if ok:
                passed_count += 1
            total_cost += run.total_cost_usd
            case_results.append(
                {
                    "id": case["id"],
                    "network": net_name,
                    "passed": ok,
                    "final_status": run.status,
                    "cost_usd": run.total_cost_usd,
                }
            )

        count = len(cases)
        pass_rate = round(passed_count / count, 4) if count else 0.0
        avg_cost = round(total_cost / count, 6) if count else 0.0
        net_thresh = thresholds.get("networks", {}).get(net_name, {})
        net_gate = pass_rate >= float(net_thresh.get("min_pass_rate", 0.9))

        per_network[net_name] = {
            "total": count,
            "passed": passed_count,
            "pass_rate": pass_rate,
            "avg_cost_usd": avg_cost,
            "gate_passed": net_gate,
        }

    total_cases = len(case_results)
    total_passed = sum(1 for c in case_results if c["passed"])
    overall_rate = round(total_passed / total_cases, 4) if total_cases else 0.0
    audit_valid, _ = orch.audit_log.verify_chain()

    gate_passed = (
        overall_rate >= float(thresholds.get("min_overall_pass_rate", 0.9))
        and all(v["gate_passed"] for v in per_network.values())
        and audit_valid
    )

    return {
        "total_cases": total_cases,
        "total_passed": total_passed,
        "overall_pass_rate": overall_rate,
        "audit_chain_valid": audit_valid,
        "gate_passed": gate_passed,
        "per_network": per_network,
        "cases": case_results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run agent-platform eval suite & threshold gate")
    parser.add_argument("--output", default="", help="Optional JSON report path")
    parser.add_argument(
        "--fail-on-threshold",
        action="store_true",
        help="Exit non-zero if any network fails evals/thresholds.yaml",
    )
    args = parser.parse_args()

    report = asyncio.run(run_eval_suite())
    text = json.dumps(report, indent=2)
    print(text)
    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(text, encoding="utf-8")

    if args.fail_on_threshold and not report["gate_passed"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
