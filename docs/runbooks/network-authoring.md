# Runbook: Authoring & Testing a New Agent Network

1. Create `networks/<name>.yaml` following the `sdlc.yaml` schema (`agents`, `entrypoint`, `risk_tier`, `tools`, `allowed_downstream_agents`, `max_steps`, `token_budget`).
2. Add eval scenarios under `evals/cases/<name>.yaml` and register thresholds in `evals/thresholds.yaml`.
3. Validate locally with `pytest tests/unit/test_m1_network_schema.py tests/evals/test_eval_gate.py`.
