//! The guard every agent step passes through before a tool runs.
//!
//! * [`policy`]: allow, needs approval or deny for a proposed tool call. Two engines give
//!   the same answer: native Rust rules (fast path) and the repo's Rego policy evaluated
//!   in-process with `regorus`, so the `.rego` file is the rule set that actually runs.
//! * [`budgets`]: per-agent token limits and a per-run cost cap.
//! * [`kill_switch`]: global and per-run emergency stop.

pub mod budgets;
pub mod kill_switch;
pub mod policy;

pub use budgets::{BudgetExceeded, BudgetTracker};
pub use kill_switch::KillSwitchRegistry;
pub use policy::{
    evaluate_native, is_read_only_tool, AutonomyMode, Decision, Environment, PolicyInput,
    RegoPolicy, RiskTier, Verdict,
};
