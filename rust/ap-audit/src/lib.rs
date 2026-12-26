//! Append-only, SHA-256 hash-chained audit ledger.
//!
//! Each entry's hash covers the previous entry's hash, so changing or removing any entry
//! breaks every hash after it. The hash input and the payload encoding match the original
//! Python implementation in `safety/audit_log.py`, so logs written by either side verify
//! on the other.

pub mod pyjson;
#[cfg(feature = "sqlite")]
pub mod store;

use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use time::OffsetDateTime;

/// Hash used as `prev_hash` for the first entry.
pub const GENESIS_HASH: &str = "0000000000000000000000000000000000000000000000000000000000000000";

/// One ledger entry, field for field the same as the Python `AuditEntry` model.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct AuditEntry {
    pub seq: u64,
    pub run_id: String,
    pub event_type: String,
    pub actor: String,
    pub payload_json: String,
    pub timestamp: String,
    pub prev_hash: String,
    pub entry_hash: String,
}

/// Hex SHA-256 of `prev|seq|run_id|event_type|actor|payload_json|timestamp`.
pub fn entry_hash(
    seq: u64,
    run_id: &str,
    event_type: &str,
    actor: &str,
    payload_json: &str,
    timestamp: &str,
    prev_hash: &str,
) -> String {
    let mut hasher = Sha256::new();
    hasher.update(prev_hash.as_bytes());
    hasher.update(b"|");
    hasher.update(seq.to_string().as_bytes());
    hasher.update(b"|");
    hasher.update(run_id.as_bytes());
    hasher.update(b"|");
    hasher.update(event_type.as_bytes());
    hasher.update(b"|");
    hasher.update(actor.as_bytes());
    hasher.update(b"|");
    hasher.update(payload_json.as_bytes());
    hasher.update(b"|");
    hasher.update(timestamp.as_bytes());
    hex::encode(hasher.finalize())
}

/// Format a UTC time the way Python's `datetime.now(UTC).isoformat()` does:
/// microseconds only when they are non-zero, and a `+00:00` offset.
/// The time is converted to UTC first.
pub fn python_isoformat(ts: OffsetDateTime) -> String {
    let ts = ts.to_offset(time::UtcOffset::UTC);
    let base = format!(
        "{:04}-{:02}-{:02}T{:02}:{:02}:{:02}",
        ts.year(),
        u8::from(ts.month()),
        ts.day(),
        ts.hour(),
        ts.minute(),
        ts.second()
    );
    match ts.microsecond() {
        0 => format!("{base}+00:00"),
        micros => format!("{base}.{micros:06}+00:00"),
    }
}

/// Current UTC time in Python `isoformat()` form.
pub fn now_isoformat() -> String {
    python_isoformat(OffsetDateTime::now_utc())
}

impl AuditEntry {
    /// Build the next entry after `prev_hash` with an already-serialized payload.
    pub fn build(
        seq: u64,
        run_id: &str,
        event_type: &str,
        actor: &str,
        payload_json: String,
        timestamp: String,
        prev_hash: &str,
    ) -> Self {
        let entry_hash = entry_hash(
            seq,
            run_id,
            event_type,
            actor,
            &payload_json,
            &timestamp,
            prev_hash,
        );
        Self {
            seq,
            run_id: run_id.to_string(),
            event_type: event_type.to_string(),
            actor: actor.to_string(),
            payload_json,
            timestamp,
            prev_hash: prev_hash.to_string(),
            entry_hash,
        }
    }

    /// Recompute this entry's hash from its fields.
    pub fn recompute_hash(&self) -> String {
        entry_hash(
            self.seq,
            &self.run_id,
            &self.event_type,
            &self.actor,
            &self.payload_json,
            &self.timestamp,
            &self.prev_hash,
        )
    }
}

/// Anything that exposes the fields an entry hash covers. Lets the verifier walk
/// Rust entries and Python objects without copying them into a new structure.
pub trait ChainLink {
    fn seq(&self) -> u64;
    fn prev_hash(&self) -> &str;
    fn entry_hash(&self) -> &str;
    fn recompute(&self) -> String;
}

impl ChainLink for AuditEntry {
    fn seq(&self) -> u64 {
        self.seq
    }
    fn prev_hash(&self) -> &str {
        &self.prev_hash
    }
    fn entry_hash(&self) -> &str {
        &self.entry_hash
    }
    fn recompute(&self) -> String {
        self.recompute_hash()
    }
}

/// Walk the chain from the genesis hash. Returns the sequence number of the first
/// broken entry, or `None` when every link holds.
pub fn first_broken<L: ChainLink>(entries: impl IntoIterator<Item = L>) -> Option<u64> {
    let mut expected_prev = GENESIS_HASH.to_string();
    for entry in entries {
        if entry.prev_hash() != expected_prev || entry.recompute() != entry.entry_hash() {
            return Some(entry.seq());
        }
        expected_prev = entry.entry_hash().to_string();
    }
    None
}

/// In-memory ledger. The gateway pairs it with the SQLite store for persistence.
#[derive(Debug, Default, Clone)]
pub struct Ledger {
    entries: Vec<AuditEntry>,
}

impl Ledger {
    pub fn new() -> Self {
        Self::default()
    }

    /// Rebuild a ledger from stored entries; the caller should verify it first.
    pub fn from_entries(entries: Vec<AuditEntry>) -> Self {
        Self { entries }
    }

    pub fn last_hash(&self) -> &str {
        self.entries
            .last()
            .map(|e| e.entry_hash.as_str())
            .unwrap_or(GENESIS_HASH)
    }

    /// Append an event with a JSON payload, timestamped now.
    pub fn append(
        &mut self,
        run_id: &str,
        event_type: &str,
        actor: &str,
        payload: &serde_json::Value,
    ) -> &AuditEntry {
        self.append_at(
            run_id,
            event_type,
            actor,
            payload,
            OffsetDateTime::now_utc(),
        )
    }

    /// Append with an explicit timestamp (tests and replays).
    pub fn append_at(
        &mut self,
        run_id: &str,
        event_type: &str,
        actor: &str,
        payload: &serde_json::Value,
        at: OffsetDateTime,
    ) -> &AuditEntry {
        let seq = self.entries.len() as u64 + 1;
        let entry = AuditEntry::build(
            seq,
            run_id,
            event_type,
            actor,
            pyjson::dumps_sorted(payload),
            python_isoformat(at),
            self.last_hash(),
        );
        self.entries.push(entry);
        self.entries.last().expect("just pushed")
    }

    pub fn entries(&self) -> &[AuditEntry] {
        &self.entries
    }

    pub fn entries_for_run<'a>(&'a self, run_id: &'a str) -> impl Iterator<Item = &'a AuditEntry> {
        self.entries.iter().filter(move |e| e.run_id == run_id)
    }

    pub fn len(&self) -> usize {
        self.entries.len()
    }

    pub fn is_empty(&self) -> bool {
        self.entries.is_empty()
    }

    /// `(true, None)` when intact, `(false, Some(seq))` at the first broken entry.
    pub fn verify(&self) -> (bool, Option<u64>) {
        match first_broken(self.entries.iter().cloned()) {
            None => (true, None),
            Some(seq) => (false, Some(seq)),
        }
    }

    #[doc(hidden)]
    pub fn entries_mut_for_tests(&mut self) -> &mut Vec<AuditEntry> {
        &mut self.entries
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    use time::macros::datetime;

    #[test]
    fn isoformat_matches_python() {
        let with_micros = datetime!(2026-12-26 17:10:08.000123 UTC);
        assert_eq!(
            python_isoformat(with_micros),
            "2026-12-26T17:10:08.000123+00:00"
        );
        let whole = datetime!(2026-12-26 17:10:08 UTC);
        assert_eq!(python_isoformat(whole), "2026-12-26T17:10:08+00:00");
        let other_offset = datetime!(2026-12-26 22:40:08.5 +05:30);
        assert_eq!(
            python_isoformat(other_offset),
            "2026-12-26T17:10:08.500000+00:00"
        );
    }

    #[test]
    fn known_hash_matches_python() {
        // Value produced by the Python implementation for the same inputs.
        let h = entry_hash(
            1,
            "r1",
            "RUN_STARTED",
            "orchestrator",
            r#"{"step":1}"#,
            "2026-12-26T17:10:08+00:00",
            GENESIS_HASH,
        );
        assert_eq!(
            h,
            "df924822e9eab60f3dda8b6b335ea75582a860ab4d87e8e79742ef369867dffd"
        );
    }

    #[test]
    fn tampering_is_detected_at_the_changed_entry() {
        let mut ledger = Ledger::new();
        ledger.append("r1", "RUN_STARTED", "orchestrator", &json!({"step": 1}));
        ledger.append("r1", "OPA_DECISION", "coding", &json!({"verdict": "allow"}));
        ledger.append("r1", "RUN_COMPLETED", "orchestrator", &json!({"steps": 2}));
        assert_eq!(ledger.verify(), (true, None));
        ledger.entries_mut_for_tests()[1].payload_json = r#"{"verdict":"deny"}"#.into();
        assert_eq!(ledger.verify(), (false, Some(2)));
    }
}
