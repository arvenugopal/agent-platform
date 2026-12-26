//! The native rules must reproduce every decision recorded from the Python engine.
use ap_guard::{evaluate_native, Decision, PolicyInput};
use serde::Deserialize;

#[derive(Deserialize)]
struct Row {
    input: PolicyInput,
    decision: Decision,
}

#[test]
fn native_rules_match_python_golden_decisions() {
    let raw = include_str!("../../../parity/golden/policy_decisions.json");
    let rows: Vec<Row> = serde_json::from_str(raw).unwrap();
    assert_eq!(rows.len(), 1152);
    for row in rows {
        assert_eq!(evaluate_native(&row.input), row.decision, "{:?}", row.input);
    }
}
