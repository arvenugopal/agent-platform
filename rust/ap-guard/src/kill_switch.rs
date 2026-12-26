use std::collections::HashMap;

/// Global and per-run emergency stop.
#[derive(Debug, Clone, Default)]
pub struct KillSwitchRegistry {
    pub global_active: bool,
    pub global_reason: String,
    pub run_switches: HashMap<String, String>,
}

impl KillSwitchRegistry {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn set_global(&mut self, active: bool, reason: &str) {
        self.global_active = active;
        self.global_reason = if active {
            reason.to_string()
        } else {
            String::new()
        };
    }

    pub fn set_run(&mut self, run_id: &str, active: bool, reason: &str) {
        if active {
            let reason = if reason.is_empty() {
                "Operator aborted run"
            } else {
                reason
            };
            self.run_switches
                .insert(run_id.to_string(), reason.to_string());
        } else {
            self.run_switches.remove(run_id);
        }
    }

    pub fn is_killed(&self, run_id: &str) -> (bool, String) {
        if self.global_active {
            let reason = if self.global_reason.is_empty() {
                "Global kill switch active".to_string()
            } else {
                self.global_reason.clone()
            };
            return (true, reason);
        }
        match self.run_switches.get(run_id) {
            Some(reason) => (true, reason.clone()),
            None => (false, String::new()),
        }
    }
}
