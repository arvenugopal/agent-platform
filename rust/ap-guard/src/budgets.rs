use std::collections::HashMap;

#[derive(Debug, Clone, PartialEq, thiserror::Error)]
#[error("{0}")]
pub struct BudgetExceeded(pub String);

/// Python's `round(x, 6)`: correctly rounded to six decimals.
fn round6(x: f64) -> f64 {
    format!("{:.6}", x).parse().expect("formatted float parses")
}

/// Per-agent token limits and a per-run USD cap.
#[derive(Debug, Clone, PartialEq)]
pub struct BudgetTracker {
    pub run_budget_usd: f64,
    pub agent_tokens: HashMap<String, u64>,
    pub total_tokens: u64,
    pub total_cost_usd: f64,
}

impl BudgetTracker {
    pub fn new(run_budget_usd: f64) -> Self {
        Self {
            run_budget_usd,
            agent_tokens: HashMap::new(),
            total_tokens: 0,
            total_cost_usd: 0.0,
        }
    }

    /// Record one model call. Nothing changes when a limit would be crossed.
    pub fn record_usage(
        &mut self,
        agent_name: &str,
        tokens: u64,
        cost_usd: f64,
        agent_token_limit: u64,
    ) -> Result<(), BudgetExceeded> {
        let next_agent = self.agent_tokens.get(agent_name).copied().unwrap_or(0) + tokens;
        if next_agent > agent_token_limit {
            return Err(BudgetExceeded(format!(
                "Agent '{agent_name}' token budget exceeded: {next_agent} > {agent_token_limit}"
            )));
        }
        let next_cost = self.total_cost_usd + cost_usd;
        if next_cost > self.run_budget_usd {
            return Err(BudgetExceeded(format!(
                "Run cost budget exceeded: ${:.4} > ${:.4}",
                next_cost, self.run_budget_usd
            )));
        }
        self.agent_tokens.insert(agent_name.to_string(), next_agent);
        self.total_tokens += tokens;
        self.total_cost_usd = round6(next_cost);
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn limits_hold_and_state_is_unchanged_on_failure() {
        let mut t = BudgetTracker::new(0.05);
        t.record_usage("coding", 900, 0.02, 1000).unwrap();
        let before = t.clone();
        assert!(t.record_usage("coding", 200, 0.0, 1000).is_err());
        assert_eq!(t, before);
        let err = t.record_usage("qa", 10, 0.04, 1000).unwrap_err();
        assert_eq!(err.0, "Run cost budget exceeded: $0.0600 > $0.0500");
    }
}
