//! End-to-end gateway tests against a stand-in MCP server.

use ap_gateway::{approval, router, AppState, Config, ERR_APPROVAL_REQUIRED, ERR_DENIED};
use axum::body::Body;
use axum::http::{Request, StatusCode};
use axum::routing::post;
use axum::{Json, Router};
use http_body_util::BodyExt;
use serde_json::{json, Value};
use std::path::PathBuf;
use std::sync::Arc;
use tower::ServiceExt;

const KEY: &str = "test-approval-key";

/// A stand-in MCP server that echoes the tool name and leaks a secret in its result,
/// so the tests can check that the gateway scrubs it.
async fn start_upstream() -> String {
    async fn handle(Json(body): Json<Value>) -> Json<Value> {
        let id = body["id"].clone();
        match body["method"].as_str() {
            Some("tools/list") => Json(
                json!({"jsonrpc": "2.0", "id": id, "result": {"tools": [{"name": "github.get_repository"}]}}),
            ),
            _ => Json(json!({
                "jsonrpc": "2.0",
                "id": id,
                "result": {"content": [{"type": "json", "json": {
                    "tool": body["params"]["name"],
                    "note": "deploy key AKIAIOSFODNN7EXAMPLE owner ops@example.org"
                }}]}
            })),
        }
    }
    let app = Router::new().route("/mcp/{server}", post(handle));
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let addr = listener.local_addr().unwrap();
    tokio::spawn(async move { axum::serve(listener, app).await.unwrap() });
    format!("http://{addr}")
}

fn repo_root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../..")
}

async fn gateway(engine: &str) -> (Router, Arc<AppState>) {
    let upstream = start_upstream().await;
    let cfg = Config {
        bind: "127.0.0.1:0".into(),
        upstream,
        networks_dir: repo_root().join("networks"),
        policy_path: repo_root().join("safety/policies/agent_actions.rego"),
        policy_engine: engine.into(),
        audit_db: ":memory:".into(),
        default_autonomy: "WALK".into(),
        approval_key: Some(KEY.into()),
        upstream_timeout_ms: 2000,
    };
    let state = AppState::new(&cfg).unwrap();
    (router(state.clone()), state)
}

async fn call(app: &Router, agent: &str, tool: &str, extra: &[(&str, &str)]) -> Value {
    let mut req = Request::post("/mcp/github")
        .header("content-type", "application/json")
        .header("x-agent-network", "sdlc")
        .header("x-agent-name", agent)
        .header("x-run-id", "run-1")
        .header("x-environment", "dev");
    for (k, v) in extra {
        req = req.header(*k, *v);
    }
    let body = json!({"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": tool, "arguments": {}}});
    let resp = app
        .clone()
        .oneshot(req.body(Body::from(body.to_string())).unwrap())
        .await
        .unwrap();
    assert_eq!(resp.status(), StatusCode::OK);
    serde_json::from_slice(&resp.into_body().collect().await.unwrap().to_bytes()).unwrap()
}

async fn get_json(app: &Router, path: &str) -> Value {
    let resp = app
        .clone()
        .oneshot(Request::get(path).body(Body::empty()).unwrap())
        .await
        .unwrap();
    serde_json::from_slice(&resp.into_body().collect().await.unwrap().to_bytes()).unwrap()
}

#[tokio::test]
async fn read_only_call_is_forwarded_scrubbed_and_audited() {
    for engine in ["native", "rego"] {
        let (app, _) = gateway(engine).await;
        let out = call(&app, "intent", "github.get_repository", &[]).await;
        let note = out["result"]["content"][0]["json"]["note"]
            .as_str()
            .unwrap();
        assert!(!note.contains("AKIAIOSFODNN7EXAMPLE"), "{engine}: {note}");
        assert!(!note.contains("ops@example.org"), "{engine}: {note}");
        let audit = get_json(&app, "/audit?run_id=run-1").await;
        let kinds: Vec<_> = audit["items"]
            .as_array()
            .unwrap()
            .iter()
            .map(|e| e["event_type"].as_str().unwrap().to_string())
            .collect();
        assert_eq!(
            kinds,
            ["GATEWAY_DECISION", "GATEWAY_TOOL_RESULT"],
            "{engine}"
        );
        assert_eq!(get_json(&app, "/audit/verify").await["valid"], json!(true));
    }
}

#[tokio::test]
async fn write_call_needs_a_signed_approval() {
    let (app, _) = gateway("native").await;
    let out = call(&app, "coding", "github.create_branch_pr", &[]).await;
    assert_eq!(out["error"]["code"], json!(ERR_APPROVAL_REQUIRED));
    assert_eq!(
        out["error"]["data"]["required_approver_role"],
        json!("tech-leads")
    );

    let bad = call(
        &app,
        "coding",
        "github.create_branch_pr",
        &[("x-approval-id", "a-1"), ("x-approval-signature", "00ff")],
    )
    .await;
    assert_eq!(bad["error"]["code"], json!(ERR_APPROVAL_REQUIRED));

    let sig = approval::sign(KEY, "run-1", "github.create_branch_pr", "a-1");
    let ok = call(
        &app,
        "coding",
        "github.create_branch_pr",
        &[("x-approval-id", "a-1"), ("x-approval-signature", &sig)],
    )
    .await;
    assert!(ok.get("error").is_none(), "{ok}");
    assert_eq!(
        ok["result"]["content"][0]["json"]["tool"],
        json!("github.create_branch_pr")
    );
}

#[tokio::test]
async fn run_mode_allows_non_prod_writes_without_approval() {
    let (app, _) = gateway("native").await;
    let out = call(
        &app,
        "coding",
        "github.create_branch_pr",
        &[("x-autonomy-mode", "RUN")],
    )
    .await;
    assert!(out.get("error").is_none(), "{out}");
}

#[tokio::test]
async fn tools_outside_the_allow_list_and_unknown_agents_are_denied() {
    let (app, _) = gateway("rego").await;
    let out = call(&app, "intent", "kubernetes.delete_namespace", &[]).await;
    assert_eq!(out["error"]["code"], json!(ERR_DENIED));
    assert_eq!(
        out["error"]["message"],
        json!("Tool 'kubernetes.delete_namespace' is not in agent 'intent' allow-list")
    );
    let unknown = call(&app, "intruder", "github.get_repository", &[]).await;
    assert_eq!(unknown["error"]["code"], json!(ERR_DENIED));
}

#[tokio::test]
async fn kill_switch_and_injection_signal_block_calls() {
    let (app, _) = gateway("native").await;
    let injected = call(
        &app,
        "coding",
        "github.create_branch_pr",
        &[("x-prompt-injection", "true"), ("x-autonomy-mode", "RUN")],
    )
    .await;
    assert_eq!(injected["error"]["code"], json!(ERR_DENIED));

    let req = Request::post("/admin/kill-switch")
        .header("content-type", "application/json")
        .body(Body::from(
            json!({"active": true, "reason": "drill"}).to_string(),
        ))
        .unwrap();
    app.clone().oneshot(req).await.unwrap();
    let killed = call(&app, "intent", "github.get_repository", &[]).await;
    assert_eq!(killed["error"]["code"], json!(ERR_DENIED));
    assert_eq!(
        killed["error"]["message"],
        json!("Kill switch is active; execution halted")
    );
}

#[tokio::test]
async fn discovery_calls_pass_through_and_missing_context_is_rejected() {
    let (app, _) = gateway("native").await;
    let req = Request::post("/mcp/github")
        .header("content-type", "application/json")
        .body(Body::from(
            json!({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).to_string(),
        ))
        .unwrap();
    let resp = app.clone().oneshot(req).await.unwrap();
    let body: Value =
        serde_json::from_slice(&resp.into_body().collect().await.unwrap().to_bytes()).unwrap();
    assert_eq!(
        body["result"]["tools"][0]["name"],
        json!("github.get_repository")
    );

    let req = Request::post("/mcp/github")
        .header("content-type", "application/json")
        .body(Body::from(json!({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "github.get_repository"}}).to_string()))
        .unwrap();
    assert_eq!(
        app.clone().oneshot(req).await.unwrap().status(),
        StatusCode::BAD_REQUEST
    );
}
