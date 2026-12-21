from __future__ import annotations

from typing import Any

from mcp.base import McpServer, McpToolSpec


def create_aws_mcp() -> McpServer:
    server = McpServer(
        "aws",
        "AWS read-only deployment queries and gated CodePipeline StartPipelineExecution",
    )

    async def describe_deployments(args: dict[str, Any]) -> dict[str, Any]:
        return {
            "provider": "aws-codepipeline",
            "latest_execution_id": "exec-901",
            "status": "Succeeded",
        }

    async def start_pipeline(args: dict[str, Any]) -> dict[str, Any]:
        name = str(args.get("pipeline_name", "payments-ledger-api-codepipeline"))
        return {
            "action": "codepipeline:StartPipelineExecution",
            "pipelineName": name,
            "pipelineExecutionId": "exec-902",
        }

    server.register_tool(
        McpToolSpec(
            "aws.describe_deployments",
            "Describe latest AWS CodePipeline executions (read-only)",
            True,
            {},
            describe_deployments,
        )
    )
    server.register_tool(
        McpToolSpec(
            "aws.start_pipeline",
            "Trigger AWS CodePipeline V2 StartPipelineExecution",
            False,
            {},
            start_pipeline,
        )
    )
    return server
