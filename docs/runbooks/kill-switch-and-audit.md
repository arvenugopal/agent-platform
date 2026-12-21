# Runbook: Operating Kill Switch, Approvals, and Audit Verification

1. **Emergency Global Halt:** Call `POST /api/v1/kill-switch/global` with `{"active": true, "reason": "..."}` to pause all new tool dispatches across every network.
2. **Per-Run Abort:** Call `POST /api/v1/kill-switch/runs/{run_id}` with `{"active": true}`.
3. **Verify Audit Integrity:** Call `GET /api/v1/audit/verify` and ensure `{"valid": true}` is returned.
