//! Tool gateway for agent-platform.
//!
//! Every tool call an agent makes over MCP comes through here. For each `tools/call` the
//! gateway looks up the agent's allow-list, asks the guard for a decision, records the
//! decision in the hash-chained audit ledger, forwards allowed calls to the MCP server,
//! and scrubs secrets and personal data from the result before the agent sees it.
//! Calls that need a human yes only pass with a signed approval.

pub mod approval;
pub mod config;
pub mod networks;

use ap_audit::{store::SqliteStore, Ledger};
use ap_guard::{
    evaluate_native, AutonomyMode, Decision, Environment, KillSwitchRegistry, PolicyInput,
    RegoPolicy, Verdict,
};
use axum::extract::{Path, Query, State};
use axum::http::{HeaderMap, StatusCode};
use axum::routing::{get, post};
use axum::{Json, Router};
use serde::Deserialize;
use serde_json::{json, Value};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};
use tower_http::limit::RequestBodyLimitLayer;
use tower_http::trace::TraceLayer;

pub use config::Config;
use networks::AgentIndex;

/// JSON-RPC error codes the gateway adds on top of the MCP ones.
pub const ERR_APPROVAL_REQUIRED: i64 = -32001;
pub const ERR_DENIED: i64 = -32003;
pub const ERR_UPSTREAM: i64 = -32010;

pub enum PolicyEngine {
    Native,
    Rego(Box<Mutex<RegoPolicy>>),
}

struct Audit {
    ledger: Ledger,
    store: SqliteStore,
}

pub struct AppState {
    agents: AgentIndex,
    policy: PolicyEngine,
    audit: Mutex<Audit>,
    kill_switch: Mutex<KillSwitchRegistry>,
    http: reqwest::Client,
    upstream: String,
    default_autonomy: AutonomyMode,
    approval_key: Option<String>,
}

#[derive(Debug, thiserror::Error)]
pub enum StartError {
    #[error("networks: {0}")]
    Networks(String),
    #[error("policy: {0}")]
    Policy(String),
    #[error("audit: {0}")]
    Audit(#[from] ap_audit::store::StoreError),
    #[error("config: {0}")]
    Config(String),
}

impl AppState {
    pub fn new(cfg: &Config) -> Result<Arc<Self>, StartError> {
        let agents = networks::load(&cfg.networks_dir).map_err(StartError::Networks)?;
        let policy = match cfg.policy_engine.as_str() {
            "native" => PolicyEngine::Native,
            "rego" => {
                let source = std::fs::read_to_string(&cfg.policy_path).map_err(|e| {
                    StartError::Policy(format!("{}: {e}", cfg.policy_path.display()))
                })?;
                let rego = RegoPolicy::from_source(
                    &cfg.policy_path.display().to_string(),
                    &source,
                    "data.agent_platform.safety.decision",
                )
                .map_err(|e| StartError::Policy(e.to_string()))?;
                PolicyEngine::Rego(Box::new(Mutex::new(rego)))
            }
            other => {
                return Err(StartError::Config(format!(
                    "unknown policy engine '{other}'"
                )))
            }
        };
        let store = SqliteStore::open(&cfg.audit_db)?;
        let ledger = store.load_verified()?;
        let http = reqwest::Client::builder()
            .timeout(Duration::from_millis(cfg.upstream_timeout_ms))
            .build()
            .map_err(|e| StartError::Config(e.to_string()))?;
        Ok(Arc::new(Self {
            agents,
            policy,
            audit: Mutex::new(Audit { ledger, store }),
            kill_switch: Mutex::new(KillSwitchRegistry::new()),
            http,
            upstream: cfg.upstream.trim_end_matches('/').to_string(),
            default_autonomy: cfg.default_autonomy.parse().map_err(StartError::Config)?,
            approval_key: cfg.approval_key.clone(),
        }))
    }

    fn decide(&self, input: &PolicyInput) -> Result<Decision, String> {
        match &self.policy {
            PolicyEngine::Native => Ok(evaluate_native(input)),
            PolicyEngine::Rego(rego) => rego
                .lock()
                .map_err(|_| "policy lock poisoned".to_string())?
                .evaluate(input)
                .map_err(|e| e.to_string()),
        }
    }

    /// Append to the in-memory chain and the SQLite file together.
    fn audit(&self, run_id: &str, event_type: &str, actor: &str, payload: Value) {
        let Ok(mut audit) = self.audit.lock() else {
            tracing::error!(
                "audit lock poisoned; event {event_type} for run {run_id} not recorded"
            );
            return;
        };
        let entry = audit
            .ledger
            .append(run_id, event_type, actor, &payload)
            .clone();
        if let Err(e) = audit.store.insert(&entry) {
            tracing::error!(error = %e, seq = entry.seq, "audit entry not persisted");
        }
    }
}

pub fn router(state: Arc<AppState>) -> Router {
    Router::new()
        .route("/healthz", get(healthz))
        .route("/mcp/{server}", post(mcp))
        .route("/admin/kill-switch", post(kill_switch))
        .route("/audit", get(audit_entries))
        .route("/audit/verify", get(audit_verify))
        .layer(RequestBodyLimitLayer::new(1024 * 1024))
        .layer(TraceLayer::new_for_http())
        .with_state(state)
}

async fn healthz(State(state): State<Arc<AppState>>) -> Json<Value> {
    let entries = state.audit.lock().map(|a| a.ledger.len()).unwrap_or(0);
    let global_kill = state
        .kill_switch
        .lock()
        .map(|k| k.global_active)
        .unwrap_or(true);
    Json(json!({
        "status": "ok",
        "agents": state.agents.len(),
        "policy_engine": match state.policy { PolicyEngine::Native => "native", PolicyEngine::Rego(_) => "rego" },
        "audit_entries": entries,
        "global_kill_switch": global_kill,
    }))
}

/// Caller context sent as headers by the orchestrator.
struct CallContext {
    network: String,
    agent: String,
    run_id: String,
    environment: Environment,
    autonomy: AutonomyMode,
    injection: bool,
    approval_id: Option<String>,
    approval_signature: Option<String>,
}

fn header<'a>(headers: &'a HeaderMap, name: &str) -> Option<&'a str> {
    headers
        .get(name)
        .and_then(|v| v.to_str().ok())
        .map(str::trim)
        .filter(|v| !v.is_empty())
}

fn context(headers: &HeaderMap, default_autonomy: AutonomyMode) -> Result<CallContext, String> {
    let required = |name: &str| {
        header(headers, name)
            .map(str::to_string)
            .ok_or(format!("missing header {name}"))
    };
    Ok(CallContext {
        network: required("x-agent-network")?,
        agent: required("x-agent-name")?,
        run_id: required("x-run-id")?,
        environment: header(headers, "x-environment").unwrap_or("dev").parse()?,
        autonomy: match header(headers, "x-autonomy-mode") {
            Some(v) => v.parse()?,
            None => default_autonomy,
        },
        injection: matches!(header(headers, "x-prompt-injection"), Some("1" | "true")),
        approval_id: header(headers, "x-approval-id").map(str::to_string),
        approval_signature: header(headers, "x-approval-signature").map(str::to_string),
    })
}

fn rpc_error(id: &Value, code: i64, message: impl Into<String>, data: Value) -> Json<Value> {
    Json(
        json!({"jsonrpc": "2.0", "id": id, "error": {"code": code, "message": message.into(), "data": data}}),
    )
}

async fn forward(state: &AppState, server: &str, payload: &Value) -> Result<Value, String> {
    let url = format!("{}/mcp/{}", state.upstream, server);
    let resp = state
        .http
        .post(&url)
        .json(payload)
        .send()
        .await
        .map_err(|e| e.to_string())?;
    if !resp.status().is_success() {
        return Err(format!("upstream returned HTTP {}", resp.status()));
    }
    resp.json::<Value>().await.map_err(|e| e.to_string())
}

/// Scrub every string in a JSON value. Returns how many redactions were made.
fn scrub_value(value: &mut Value, channel: &mut ap_scrub::PrivateDataChannel) -> usize {
    match value {
        Value::String(s) => {
            let (clean, tokens) = channel.scrub_for_prompt(s);
            if !tokens.is_empty() {
                *s = clean;
            }
            tokens.len()
        }
        Value::Array(items) => items.iter_mut().map(|v| scrub_value(v, channel)).sum(),
        Value::Object(map) => map.values_mut().map(|v| scrub_value(v, channel)).sum(),
        _ => 0,
    }
}

async fn mcp(
    State(state): State<Arc<AppState>>,
    Path(server): Path<String>,
    headers: HeaderMap,
    Json(payload): Json<Value>,
) -> Result<Json<Value>, (StatusCode, String)> {
    let id = payload.get("id").cloned().unwrap_or(json!(1));
    let method = payload
        .get("method")
        .and_then(Value::as_str)
        .unwrap_or_default()
        .to_string();

    // Discovery calls change nothing, so they pass straight through.
    if method != "tools/call" {
        return forward(&state, &server, &payload)
            .await
            .map(Json)
            .map_err(|e| (StatusCode::BAD_GATEWAY, e));
    }

    let ctx =
        context(&headers, state.default_autonomy).map_err(|e| (StatusCode::BAD_REQUEST, e))?;
    let tool_name = payload
        .pointer("/params/name")
        .and_then(Value::as_str)
        .unwrap_or_default()
        .to_string();
    let started = Instant::now();

    let Some(agent) = state.agents.get(&(ctx.network.clone(), ctx.agent.clone())) else {
        state.audit(
            &ctx.run_id,
            "GATEWAY_DENIED",
            &ctx.agent,
            json!({"tool": tool_name, "reason": "unknown agent"}),
        );
        return Ok(rpc_error(
            &id,
            ERR_DENIED,
            format!("Unknown agent '{}' in network '{}'", ctx.agent, ctx.network),
            json!({}),
        ));
    };

    let (killed, kill_reason) = state
        .kill_switch
        .lock()
        .map(|k| k.is_killed(&ctx.run_id))
        .unwrap_or((true, "kill switch unavailable".into()));
    let input = PolicyInput {
        agent_name: ctx.agent.clone(),
        tool_name: tool_name.clone(),
        allowed_tools: agent.tools.clone(),
        risk_tier: agent.risk_tier,
        environment: ctx.environment,
        autonomy_mode: ctx.autonomy,
        kill_switch_active: killed,
        prompt_injection_detected: ctx.injection,
    };
    let decision = state
        .decide(&input)
        .map_err(|e| (StatusCode::INTERNAL_SERVER_ERROR, e))?;
    let mut approved_by = Value::Null;
    let verdict = match decision.verdict {
        Verdict::NeedsApproval => {
            let signed = match (
                &state.approval_key,
                &ctx.approval_id,
                &ctx.approval_signature,
            ) {
                (Some(key), Some(aid), Some(sig)) => {
                    approval::verify(key, &ctx.run_id, &tool_name, aid, sig).then(|| aid.clone())
                }
                _ => None,
            };
            match signed {
                Some(aid) => {
                    approved_by = json!(aid);
                    Verdict::Allow
                }
                None => Verdict::NeedsApproval,
            }
        }
        other => other,
    };
    state.audit(
        &ctx.run_id,
        "GATEWAY_DECISION",
        &ctx.agent,
        json!({
            "tool": tool_name,
            "verdict": decision.verdict,
            "reason": decision.reason,
            "autonomy_mode": decision.autonomy_mode,
            "approval_id": approved_by,
            "kill_reason": if killed { json!(kill_reason) } else { Value::Null },
        }),
    );

    match verdict {
        Verdict::Deny => {
            return Ok(rpc_error(
                &id,
                ERR_DENIED,
                decision.reason,
                json!({"required_approver_role": decision.required_approver_role}),
            ));
        }
        Verdict::NeedsApproval => {
            return Ok(rpc_error(
                &id,
                ERR_APPROVAL_REQUIRED,
                decision.reason,
                json!({"required_approver_role": decision.required_approver_role}),
            ));
        }
        Verdict::Allow => {}
    }

    let mut result = match forward(&state, &server, &payload).await {
        Ok(v) => v,
        Err(e) => {
            state.audit(
                &ctx.run_id,
                "GATEWAY_UPSTREAM_ERROR",
                &ctx.agent,
                json!({"tool": tool_name, "error": e}),
            );
            return Ok(rpc_error(
                &id,
                ERR_UPSTREAM,
                "MCP server call failed",
                json!({"detail": e}),
            ));
        }
    };
    let mut channel = ap_scrub::PrivateDataChannel::new();
    let redactions = result
        .get_mut("result")
        .map(|r| scrub_value(r, &mut channel))
        .unwrap_or(0);
    state.audit(
        &ctx.run_id,
        "GATEWAY_TOOL_RESULT",
        &ctx.agent,
        json!({
            "tool": tool_name,
            "redactions": redactions,
            "elapsed_ms": started.elapsed().as_millis() as u64,
            "is_error": result.get("error").is_some(),
        }),
    );
    Ok(Json(result))
}

#[derive(Deserialize)]
struct KillRequest {
    active: bool,
    #[serde(default)]
    reason: String,
    run_id: Option<String>,
}

async fn kill_switch(
    State(state): State<Arc<AppState>>,
    Json(req): Json<KillRequest>,
) -> Json<Value> {
    let (global, run_killed) = {
        let mut k = state.kill_switch.lock().expect("kill switch lock");
        match &req.run_id {
            Some(run) => k.set_run(run, req.active, &req.reason),
            None => k.set_global(req.active, &req.reason),
        }
        let run_killed = req.run_id.as_deref().map(|r| k.is_killed(r).0);
        (k.global_active, run_killed)
    };
    state.audit(
        req.run_id.as_deref().unwrap_or("-"),
        "KILL_SWITCH_SET",
        "operator",
        json!({"active": req.active, "reason": req.reason, "scope": if req.run_id.is_some() { "run" } else { "global" }}),
    );
    Json(json!({"global_kill_switch": global, "run_killed": run_killed}))
}

#[derive(Deserialize)]
struct AuditQuery {
    run_id: Option<String>,
}

async fn audit_entries(
    State(state): State<Arc<AppState>>,
    Query(q): Query<AuditQuery>,
) -> Json<Value> {
    let audit = state.audit.lock().expect("audit lock");
    let items: Vec<_> = match &q.run_id {
        Some(run) => audit.ledger.entries_for_run(run).cloned().collect(),
        None => audit.ledger.entries().to_vec(),
    };
    Json(json!({"items": items}))
}

async fn audit_verify(State(state): State<Arc<AppState>>) -> Json<Value> {
    let (valid, seq) = state.audit.lock().expect("audit lock").ledger.verify();
    Json(json!({"valid": valid, "first_invalid_seq": seq}))
}
