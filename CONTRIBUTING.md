# Contributing to `agent-platform`

1. Author agent workflows declaratively in `networks/*.yaml` and validate them with `pytest`.
2. Any new MCP server under `mcp/servers/` must include contract tests in `tests/mcp/`.
3. Any eval suite or agent network addition must include test cases in `evals/cases/` and meet `evals/thresholds.yaml`.
4. Run `ruff check .`, `mypy core safety api mcp evals gateway tools`, `bandit -r core safety api mcp`, and `pytest` before opening a pull request.
