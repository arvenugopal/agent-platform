use serde::{Deserialize, Serialize};
use std::fmt;

/// Tool-name prefixes that only read state. Read-only calls skip approval.
pub const READ_ONLY_TOOL_PREFIXES: &[&str] = &[
    "jira.get_",
    "github.get_",
    "github.list_",
    "kubernetes.get_",
    "aws.describe_",
    "azure.list_",
    "gcp.get_",
    "observability.get_",
    "observability.query_",
    "cloud_control_plane.",
];

pub fn is_read_only_tool(tool_name: &str) -> bool {
    READ_ONLY_TOOL_PREFIXES
        .iter()
        .any(|p| tool_name.starts_with(p))
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Verdict {
    Allow,
    NeedsApproval,
    Deny,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum AutonomyMode {
    #[serde(rename = "CRAWL")]
    Crawl,
    #[serde(rename = "WALK")]
    Walk,
    #[serde(rename = "RUN")]
    Run,
}

impl fmt::Display for AutonomyMode {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(match self {
            AutonomyMode::Crawl => "CRAWL",
            AutonomyMode::Walk => "WALK",
            AutonomyMode::Run => "RUN",
        })
    }
}

impl std::str::FromStr for AutonomyMode {
    type Err = String;
    fn from_str(s: &str) -> Result<Self, Self::Err> {
        match s {
            "CRAWL" => Ok(Self::Crawl),
            "WALK" => Ok(Self::Walk),
            "RUN" => Ok(Self::Run),
            other => Err(format!("unknown autonomy mode '{other}'")),
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum RiskTier {
    Low,
    Medium,
    Critical,
}

impl std::str::FromStr for RiskTier {
    type Err = String;
    fn from_str(s: &str) -> Result<Self, Self::Err> {
        match s {
            "low" => Ok(Self::Low),
            "medium" => Ok(Self::Medium),
            "critical" => Ok(Self::Critical),
            other => Err(format!("unknown risk tier '{other}'")),
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Environment {
    Sandbox,
    Dev,
    Stage,
    Prod,
}

impl std::str::FromStr for Environment {
    type Err = String;
    fn from_str(s: &str) -> Result<Self, Self::Err> {
        match s {
            "sandbox" => Ok(Self::Sandbox),
            "dev" => Ok(Self::Dev),
            "stage" => Ok(Self::Stage),
            "prod" => Ok(Self::Prod),
            other => Err(format!("unknown environment '{other}'")),
        }
    }
}

/// Everything a decision depends on. Network lookups (the portal's autonomy mode)
/// happen before this point, so a decision is a pure function of its input.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct PolicyInput {
    pub agent_name: String,
    pub tool_name: String,
    pub allowed_tools: Vec<String>,
    pub risk_tier: RiskTier,
    pub environment: Environment,
    pub autonomy_mode: AutonomyMode,
    pub kill_switch_active: bool,
    pub prompt_injection_detected: bool,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Decision {
    pub verdict: Verdict,
    pub reason: String,
    pub autonomy_mode: AutonomyMode,
    pub required_approver_role: Option<String>,
}

fn decision(verdict: Verdict, reason: String, mode: AutonomyMode, role: Option<&str>) -> Decision {
    Decision {
        verdict,
        reason,
        autonomy_mode: mode,
        required_approver_role: role.map(str::to_string),
    }
}

/// Native rules, in the same order as the Rego policy.
pub fn evaluate_native(input: &PolicyInput) -> Decision {
    let mode = input.autonomy_mode;
    if input.kill_switch_active {
        return decision(
            Verdict::Deny,
            "Kill switch is active; execution halted".into(),
            mode,
            Some("platform-team"),
        );
    }
    if !input.allowed_tools.iter().any(|t| t == &input.tool_name) {
        return decision(
            Verdict::Deny,
            format!(
                "Tool '{}' is not in agent '{}' allow-list",
                input.tool_name, input.agent_name
            ),
            mode,
            Some("security-approvers"),
        );
    }
    let read_only = is_read_only_tool(&input.tool_name);
    if input.prompt_injection_detected && !read_only {
        return decision(
            Verdict::Deny,
            "Prompt injection signal blocked mutating tool invocation".into(),
            mode,
            Some("security-approvers"),
        );
    }
    if read_only {
        return decision(
            Verdict::Allow,
            format!(
                "Read-only tool '{}' allowed under {}",
                input.tool_name, mode
            ),
            mode,
            None,
        );
    }
    let critical = input.risk_tier == RiskTier::Critical || input.environment == Environment::Prod;
    if critical {
        if mode == AutonomyMode::Crawl {
            return decision(
                Verdict::Deny,
                "Critical/prod write action denied in CRAWL autonomy mode".into(),
                mode,
                Some("security-approvers"),
            );
        }
        return decision(
            Verdict::NeedsApproval,
            "Critical/prod action always requires human approver sign-off".into(),
            mode,
            Some("security-approvers"),
        );
    }
    if mode == AutonomyMode::Run {
        return decision(
            Verdict::Allow,
            format!(
                "RUN mode allows validated non-prod action '{}'",
                input.tool_name
            ),
            mode,
            None,
        );
    }
    decision(
        Verdict::NeedsApproval,
        format!(
            "Autonomy mode {} requires human review for '{}'",
            mode, input.tool_name
        ),
        mode,
        Some("tech-leads"),
    )
}

#[derive(Debug, thiserror::Error)]
pub enum RegoError {
    #[error("rego: {0}")]
    Engine(String),
    #[error("policy returned an unexpected shape: {0}")]
    Shape(String),
}

/// The repo's Rego policy, compiled once and evaluated in-process.
pub struct RegoPolicy {
    engine: regorus::Engine,
    rule: String,
}

impl Clone for RegoPolicy {
    fn clone(&self) -> Self {
        Self {
            engine: self.engine.clone(),
            rule: self.rule.clone(),
        }
    }
}

impl RegoPolicy {
    /// `rule` is the full path of the decision rule, for example
    /// `data.agent_platform.safety.decision`.
    pub fn from_source(path: &str, source: &str, rule: &str) -> Result<Self, RegoError> {
        let mut engine = regorus::Engine::new();
        engine
            .add_policy(path.to_string(), source.to_string())
            .map_err(|e| RegoError::Engine(e.to_string()))?;
        Ok(Self {
            engine,
            rule: rule.to_string(),
        })
    }

    pub fn evaluate(&mut self, input: &PolicyInput) -> Result<Decision, RegoError> {
        let mut doc = serde_json::to_value(input).map_err(|e| RegoError::Shape(e.to_string()))?;
        doc["is_read_only"] = serde_json::Value::Bool(is_read_only_tool(&input.tool_name));
        let value = regorus::Value::from_json_str(&doc.to_string())
            .map_err(|e| RegoError::Engine(e.to_string()))?;
        self.engine.set_input(value);
        let out = self
            .engine
            .eval_rule(self.rule.clone())
            .map_err(|e| RegoError::Engine(e.to_string()))?;
        let json = out
            .to_json_str()
            .map_err(|e| RegoError::Engine(e.to_string()))?;
        #[derive(Deserialize)]
        struct Raw {
            verdict: Verdict,
            reason: String,
            required_approver_role: Option<String>,
        }
        let raw: Raw =
            serde_json::from_str(&json).map_err(|e| RegoError::Shape(format!("{e}: {json}")))?;
        Ok(Decision {
            verdict: raw.verdict,
            reason: raw.reason,
            autonomy_mode: input.autonomy_mode,
            required_approver_role: raw.required_approver_role,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    pub(crate) fn all_inputs() -> Vec<PolicyInput> {
        let tools = [
            "code.apply_patch",
            "github.get_repository",
            "kubernetes.delete_namespace",
            "cloud_control_plane.get_costs",
        ];
        let mut out = Vec::new();
        for tool in tools {
            for allowed in [true, false] {
                for risk in [RiskTier::Low, RiskTier::Medium, RiskTier::Critical] {
                    for env in [
                        Environment::Sandbox,
                        Environment::Dev,
                        Environment::Stage,
                        Environment::Prod,
                    ] {
                        for mode in [AutonomyMode::Crawl, AutonomyMode::Walk, AutonomyMode::Run] {
                            for kill in [false, true] {
                                for inj in [false, true] {
                                    out.push(PolicyInput {
                                        agent_name: "coding".into(),
                                        tool_name: tool.into(),
                                        allowed_tools: if allowed {
                                            vec![tool.to_string(), "jira.get_issue".into()]
                                        } else {
                                            vec!["jira.get_issue".into()]
                                        },
                                        risk_tier: risk,
                                        environment: env,
                                        autonomy_mode: mode,
                                        kill_switch_active: kill,
                                        prompt_injection_detected: inj,
                                    });
                                }
                            }
                        }
                    }
                }
            }
        }
        out
    }

    #[test]
    fn rego_and_native_agree_on_every_combination() {
        let source = include_str!("../../../safety/policies/agent_actions.rego");
        let mut rego = RegoPolicy::from_source(
            "agent_actions.rego",
            source,
            "data.agent_platform.safety.decision",
        )
        .unwrap();
        let inputs = all_inputs();
        assert_eq!(inputs.len(), 1152);
        for input in inputs {
            let native = evaluate_native(&input);
            let from_rego = rego.evaluate(&input).unwrap();
            assert_eq!(native, from_rego, "input: {input:?}");
        }
    }
}
