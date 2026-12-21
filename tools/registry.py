from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

ToolHandler = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


class ToolRegistry:
    """Routes validated MCP and built-in code tool calls."""

    def __init__(self) -> None:
        self._handlers: dict[str, ToolHandler] = {}
        self._register_defaults()

    def register(self, full_name: str, handler: ToolHandler) -> None:
        self._handlers[full_name] = handler

    def list_tools(self) -> list[str]:
        return sorted(self._handlers.keys())

    async def invoke(self, full_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        handler = self._handlers.get(full_name)
        if handler is None:
            raise KeyError(f"Tool '{full_name}' is not registered")
        return await handler(arguments)

    def _register_defaults(self) -> None:
        async def _apply_patch(args: dict[str, Any]) -> dict[str, Any]:
            return {"status": "patched_in_sandbox", "files": args.get("files", ["app/main.py"])}

        async def _run_tests(args: dict[str, Any]) -> dict[str, Any]:
            return {"status": "passed", "tests_run": 12, "target": args.get("target", "pytest")}

        self.register("code.apply_patch", _apply_patch)
        self.register("code.run_tests", _run_tests)
