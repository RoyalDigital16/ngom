mod config;
mod db;
mod models;
mod routes;
mod worker_client;

use std::net::SocketAddr;

use axum::extract::{DefaultBodyLimit, Request};
use axum::routing::{get, patch, post};
use axum::Router;
use sentry::integrations::tower::{NewSentryLayer, SentryHttpLayer};
use sentry::integrations::tracing::{LogLayer, SpanLayer};
use tower_http::cors::{Any, CorsLayer};
use tower_http::trace::TraceLayer;
use tracing::info;
use tracing_subscriber::filter::LevelFilter;
use tracing_subscriber::prelude::*;
use tracing_subscriber::EnvFilter;

use crate::config::AppConfig;
use crate::worker_client::AppState;

#[tokio::main]
async fn main() -> anyhow::Result<()> {
    let config = AppConfig::from_env();

    let mut sentry_opts = sentry::ClientOptions::new().traces_sample_rate(0.2);
    sentry_opts.release = sentry::release_name!();
    sentry_opts.environment = Some(config.sentry_environment.clone().into());
    let _sentry_guard = sentry::init((config.sentry_dsn.clone(), sentry_opts));

    let env_filter = EnvFilter::try_from_default_env().unwrap_or_else(|_| "info".into());
    tracing_subscriber::registry()
        .with(env_filter)
        .with(tracing_subscriber::fmt::layer())
        .with(SpanLayer::new().with_filter(LevelFilter::INFO))
        .with(LogLayer::new().with_filter(LevelFilter::INFO))
        .init();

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
        .route("/api/jobs/:id/cancel", post(routes::cancel_job))
        .route("/api/jobs/:id/retry", post(routes::retry_job))
        .route("/api/jobs/:id/media/*path", get(routes::serve_media))
        .route("/api/setup/warmup", post(routes::warmup))
        .route(
            "/api/cookies",
            get(routes::get_cookies_status)
                .post(routes::upload_cookies)
                .delete(routes::delete_cookies),
        )
        .route(
            "/api/settings",
            get(routes::get_settings).put(routes::save_settings),
        )
        // Allow large video uploads (up to 2 GB)
        .layer(DefaultBodyLimit::max(2 * 1024 * 1024 * 1024))
        .layer(cors)
        .layer(TraceLayer::new_for_http())
        .layer(SentryHttpLayer::new().enable_transaction())
        .layer(NewSentryLayer::<Request>::new_from_top())
        .with_state(state);

    let addr = SocketAddr::from(([0, 0, 0, 0], port));
    info!("Ngom Rust API listening on {}", addr);

    let listener = tokio::net::TcpListener::bind(addr).await?;
    axum::serve(listener, app).await?;

    Ok(())
}
