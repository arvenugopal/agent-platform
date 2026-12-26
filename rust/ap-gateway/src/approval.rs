//! Signed approvals. When a human approves a step, the orchestrator signs
//! `run_id|tool_name|approval_id` with the shared key; the gateway checks the signature
//! before it lets a needs-approval call through.

use hmac::{Hmac, Mac};
use sha2::Sha256;

type HmacSha256 = Hmac<Sha256>;

pub fn sign(key: &str, run_id: &str, tool_name: &str, approval_id: &str) -> String {
    let mut mac = HmacSha256::new_from_slice(key.as_bytes()).expect("HMAC takes any key length");
    mac.update(format!("{run_id}|{tool_name}|{approval_id}").as_bytes());
    hex::encode(mac.finalize().into_bytes())
}

/// Constant-time check of a hex signature.
pub fn verify(
    key: &str,
    run_id: &str,
    tool_name: &str,
    approval_id: &str,
    signature: &str,
) -> bool {
    let Ok(sig) = hex::decode(signature) else {
        return false;
    };
    let mut mac = HmacSha256::new_from_slice(key.as_bytes()).expect("HMAC takes any key length");
    mac.update(format!("{run_id}|{tool_name}|{approval_id}").as_bytes());
    mac.verify_slice(&sig).is_ok()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn signatures_bind_run_tool_and_approval() {
        let sig = sign("k", "r1", "github.create_branch_pr", "a1");
        assert!(verify("k", "r1", "github.create_branch_pr", "a1", &sig));
        assert!(!verify("k", "r2", "github.create_branch_pr", "a1", &sig));
        assert!(!verify("k", "r1", "kubernetes.apply", "a1", &sig));
        assert!(!verify(
            "other",
            "r1",
            "github.create_branch_pr",
            "a1",
            &sig
        ));
        assert!(!verify("k", "r1", "github.create_branch_pr", "a1", "zz"));
    }
}
