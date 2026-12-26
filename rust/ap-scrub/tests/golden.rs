//! The scrubber must reproduce every output recorded from the Python implementation.
use ap_scrub::{scan_for_prompt_injection, PrivateDataChannel};

#[test]
fn scrubber_matches_python_golden_corpus() {
    let raw = include_str!("../../../parity/golden/scrub_corpus.json");
    let rows: Vec<serde_json::Value> = serde_json::from_str(raw).unwrap();
    for row in rows {
        let text = row["text"].as_str().unwrap();
        let mut channel = PrivateDataChannel::new();
        let (scrubbed, tokens) = channel.scrub_for_prompt(text);
        assert_eq!(scrubbed, row["scrubbed"].as_str().unwrap(), "{text}");
        let expected: Vec<String> = serde_json::from_value(row["tokens"].clone()).unwrap();
        assert_eq!(tokens, expected);
        let rules: Vec<String> = serde_json::from_value(row["injection_rules"].clone()).unwrap();
        assert_eq!(scan_for_prompt_injection(text), rules);
    }
}
