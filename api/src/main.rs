mod config;
mod db;
mod models;
mod routes;
mod worker_client;

use std::net::SocketAddr;

use axum::extract::DefaultBodyLimit;
use axum::routing::{get, patch, post};
use axum::Router;
use tower_http::cors::{Any, CorsLayer};
use tower_http::trace::TraceLayer;
use tracing::info;
use tracing_subscriber::EnvFilter;

use crate::config::AppConfig;
use crate::worker_client::AppState;

#[tokio::main]
async fn main() -> anyhow::Result<()> {
    tracing_subscriber::fmt()
        .with_env_filter(EnvFilter::try_from_default_env().unwrap_or_else(|_| "info".into()))
        .init();

    let config = AppConfig::from_env();
    tokio::fs::create_dir_all(&config.media_dir).await?;

    let port = config.port;
    let state = AppState::new(config).await;

    let cors = CorsLayer::new()
        .allow_origin(Any)
        .allow_methods(Any)
        .allow_headers(Any);

    let app = Router::new()
        .route("/health", get(routes::health))
        .route("/api/jobs", get(routes::list_jobs).post(routes::create_job))
        .route(
            "/api/jobs/:id",
            get(routes::get_job).delete(routes::delete_job),
        )
        .route("/api/jobs/:id/events", get(routes::job_events))
        .route("/api/jobs/:id/segments", patch(routes::update_segments))
        .route(
            "/api/jobs/:id/segments/:seg_id/regenerate",
            post(routes::regenerate_segment),
        )
        .route("/api/jobs/:id/render", post(routes::trigger_render))
        .route("/api/jobs/:id/media/*path", get(routes::serve_media))
        .route("/api/setup/warmup", post(routes::warmup))
        .route(
            "/api/settings",
            get(routes::get_settings).put(routes::save_settings),
        )
        // Allow large video uploads (up to 2 GB)
        .layer(DefaultBodyLimit::max(2 * 1024 * 1024 * 1024))
        .layer(cors)
        .layer(TraceLayer::new_for_http())
        .with_state(state);

    let addr = SocketAddr::from(([0, 0, 0, 0], port));
    info!("Ngom Rust API listening on {}", addr);

    let listener = tokio::net::TcpListener::bind(addr).await?;
    axum::serve(listener, app).await?;

    Ok(())
}
