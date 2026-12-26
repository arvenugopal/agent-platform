use ap_gateway::{router, AppState, Config};
use tracing_subscriber::EnvFilter;

#[tokio::main]
async fn main() {
    tracing_subscriber::fmt()
        .json()
        .with_env_filter(
            EnvFilter::try_from_default_env().unwrap_or_else(|_| EnvFilter::new("info")),
        )
        .init();

    let cfg = Config::from_env();
    let state = match AppState::new(&cfg) {
        Ok(state) => state,
        Err(e) => {
            tracing::error!(error = %e, "gateway failed to start");
            std::process::exit(1);
        }
    };
    let listener = tokio::net::TcpListener::bind(&cfg.bind)
        .await
        .unwrap_or_else(|e| panic!("cannot bind {}: {e}", cfg.bind));
    tracing::info!(bind = %cfg.bind, upstream = %cfg.upstream, engine = %cfg.policy_engine, "ap-gateway listening");
    axum::serve(listener, router(state))
        .with_graceful_shutdown(async {
            let _ = tokio::signal::ctrl_c().await;
        })
        .await
        .expect("server error");
}
