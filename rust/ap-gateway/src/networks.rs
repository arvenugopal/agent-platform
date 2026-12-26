use ap_guard::RiskTier;
use serde::Deserialize;
use std::collections::HashMap;
use std::path::Path;

/// What the gateway needs to know about each agent: which tools it may call, at what risk.
#[derive(Debug, Clone)]
pub struct AgentPolicy {
    pub tools: Vec<String>,
    pub risk_tier: RiskTier,
}

#[derive(Deserialize)]
struct NetworkFile {
    name: String,
    agents: Vec<AgentFile>,
}

#[derive(Deserialize)]
struct AgentFile {
    name: String,
    #[serde(default)]
    tools: Vec<String>,
    #[serde(default = "default_risk")]
    risk_tier: String,
}

fn default_risk() -> String {
    "medium".to_string()
}

/// Agents keyed by `(network, agent)`, loaded from the same YAML files the orchestrator uses.
pub type AgentIndex = HashMap<(String, String), AgentPolicy>;

pub fn load(dir: &Path) -> Result<AgentIndex, String> {
    let mut index = AgentIndex::new();
    let entries = std::fs::read_dir(dir).map_err(|e| format!("{}: {e}", dir.display()))?;
    for entry in entries {
        let path = entry.map_err(|e| e.to_string())?.path();
        if path.extension().and_then(|e| e.to_str()) != Some("yaml") {
            continue;
        }
        let text =
            std::fs::read_to_string(&path).map_err(|e| format!("{}: {e}", path.display()))?;
        let file: NetworkFile =
            yaml_serde::from_str(&text).map_err(|e| format!("{}: {e}", path.display()))?;
        for agent in file.agents {
            let risk_tier = agent
                .risk_tier
                .parse()
                .map_err(|e| format!("{}: {e}", path.display()))?;
            index.insert(
                (file.name.clone(), agent.name),
                AgentPolicy {
                    tools: agent.tools,
                    risk_tier,
                },
            );
        }
    }
    Ok(index)
}
