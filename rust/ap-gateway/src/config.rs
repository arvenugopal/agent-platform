use std::path::PathBuf;

/// Gateway settings, read from the environment so the same image runs on any cloud.
#[derive(Debug, Clone)]
pub struct Config {
    /// Address to listen on (`GATEWAY_BIND`, default `0.0.0.0:8090`).
    pub bind: String,
    /// Base URL of the MCP servers (`GATEWAY_UPSTREAM`); `/mcp/{server}` is appended.
    pub upstream: String,
    /// Folder of agent network YAML files (`GATEWAY_NETWORKS_DIR`).
    pub networks_dir: PathBuf,
    /// Rego policy file (`GATEWAY_POLICY`), used when `policy_engine` is `rego`.
    pub policy_path: PathBuf,
    /// `native` or `rego` (`GATEWAY_POLICY_ENGINE`).
    pub policy_engine: String,
    /// SQLite file for the audit ledger (`GATEWAY_AUDIT_DB`, `:memory:` for none).
    pub audit_db: String,
    /// Autonomy mode when the caller sends none (`GATEWAY_DEFAULT_AUTONOMY`).
    pub default_autonomy: String,
    /// Shared key that signs human approvals (`GATEWAY_APPROVAL_KEY`).
    pub approval_key: Option<String>,
    /// Upstream call timeout in milliseconds (`GATEWAY_UPSTREAM_TIMEOUT_MS`).
    pub upstream_timeout_ms: u64,
}

impl Config {
    pub fn from_env() -> Self {
        let get = |k: &str, d: &str| std::env::var(k).unwrap_or_else(|_| d.to_string());
        Self {
            bind: get("GATEWAY_BIND", "0.0.0.0:8090"),
            upstream: get("GATEWAY_UPSTREAM", "http://127.0.0.1:8000"),
            networks_dir: get("GATEWAY_NETWORKS_DIR", "networks").into(),
            policy_path: get("GATEWAY_POLICY", "safety/policies/agent_actions.rego").into(),
            policy_engine: get("GATEWAY_POLICY_ENGINE", "native"),
            audit_db: get("GATEWAY_AUDIT_DB", "gateway-audit.db"),
            default_autonomy: get("GATEWAY_DEFAULT_AUTONOMY", "WALK"),
            approval_key: std::env::var("GATEWAY_APPROVAL_KEY")
                .ok()
                .filter(|k| !k.is_empty()),
            upstream_timeout_ms: get("GATEWAY_UPSTREAM_TIMEOUT_MS", "5000")
                .parse()
                .unwrap_or(5000),
        }
    }
}
