//! SQLite persistence for the ledger. Each append is written in the same transaction
//! that checks the stored chain head, so two writers can't fork the chain.

use crate::{AuditEntry, Ledger};
use rusqlite::{params, Connection};

#[derive(Debug, thiserror::Error)]
pub enum StoreError {
    #[error("sqlite: {0}")]
    Sqlite(#[from] rusqlite::Error),
    #[error("stored chain is broken at entry {0}")]
    Broken(u64),
}

pub struct SqliteStore {
    conn: Connection,
}

impl SqliteStore {
    /// Open (or create) a ledger file. Use `":memory:"` for tests.
    pub fn open(path: &str) -> Result<Self, StoreError> {
        let conn = Connection::open(path)?;
        conn.execute_batch(
            "PRAGMA journal_mode=WAL;
             CREATE TABLE IF NOT EXISTS audit_entries (
                 seq INTEGER PRIMARY KEY,
                 run_id TEXT NOT NULL,
                 event_type TEXT NOT NULL,
                 actor TEXT NOT NULL,
                 payload_json TEXT NOT NULL,
                 timestamp TEXT NOT NULL,
                 prev_hash TEXT NOT NULL,
                 entry_hash TEXT NOT NULL UNIQUE
             );",
        )?;
        Ok(Self { conn })
    }

    /// Load every stored entry and verify the chain before handing it back.
    pub fn load_verified(&self) -> Result<Ledger, StoreError> {
        let mut stmt = self.conn.prepare(
            "SELECT seq, run_id, event_type, actor, payload_json, timestamp, prev_hash, entry_hash
             FROM audit_entries ORDER BY seq",
        )?;
        let entries = stmt
            .query_map([], |row| {
                Ok(AuditEntry {
                    seq: row.get::<_, i64>(0)? as u64,
                    run_id: row.get(1)?,
                    event_type: row.get(2)?,
                    actor: row.get(3)?,
                    payload_json: row.get(4)?,
                    timestamp: row.get(5)?,
                    prev_hash: row.get(6)?,
                    entry_hash: row.get(7)?,
                })
            })?
            .collect::<Result<Vec<_>, _>>()?;
        let ledger = Ledger::from_entries(entries);
        match ledger.verify() {
            (true, _) => Ok(ledger),
            (false, seq) => Err(StoreError::Broken(seq.unwrap_or(0))),
        }
    }

    /// Persist one entry. Fails if its `prev_hash` is not the stored chain head.
    pub fn insert(&mut self, entry: &AuditEntry) -> Result<(), StoreError> {
        let tx = self.conn.transaction()?;
        let head: Option<(i64, String)> = tx
            .query_row(
                "SELECT seq, entry_hash FROM audit_entries ORDER BY seq DESC LIMIT 1",
                [],
                |row| Ok((row.get(0)?, row.get(1)?)),
            )
            .map(Some)
            .or_else(|e| match e {
                rusqlite::Error::QueryReturnedNoRows => Ok(None),
                other => Err(other),
            })?;
        let (expected_seq, expected_prev) = match head {
            Some((seq, hash)) => (seq as u64 + 1, hash),
            None => (1, crate::GENESIS_HASH.to_string()),
        };
        if entry.seq != expected_seq || entry.prev_hash != expected_prev {
            return Err(StoreError::Broken(entry.seq));
        }
        tx.execute(
            "INSERT INTO audit_entries
             (seq, run_id, event_type, actor, payload_json, timestamp, prev_hash, entry_hash)
             VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8)",
            params![
                entry.seq as i64,
                entry.run_id,
                entry.event_type,
                entry.actor,
                entry.payload_json,
                entry.timestamp,
                entry.prev_hash,
                entry.entry_hash
            ],
        )?;
        tx.commit()?;
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn round_trips_and_refuses_forks() {
        let mut store = SqliteStore::open(":memory:").unwrap();
        let mut ledger = Ledger::new();
        let first = ledger
            .append("r1", "RUN_STARTED", "orchestrator", &json!({"a": 1}))
            .clone();
        store.insert(&first).unwrap();
        let second = ledger
            .append("r1", "RUN_COMPLETED", "orchestrator", &json!({}))
            .clone();
        store.insert(&second).unwrap();
        assert_eq!(store.load_verified().unwrap().len(), 2);
        // Re-inserting an old entry would fork the chain.
        assert!(matches!(store.insert(&first), Err(StoreError::Broken(1))));
    }
}
