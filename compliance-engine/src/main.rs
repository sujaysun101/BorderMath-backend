mod auth;
mod engine;
mod models;
mod visa_matrix;

use axum::{
    middleware,
    routing::{get, post},
    Json, Router,
};
use serde_json::{json, Value};
use std::net::SocketAddr;
use tower_http::trace::TraceLayer;
use tracing_subscriber::EnvFilter;

use crate::engine::evaluate_compliance;
use crate::models::{EvaluateComplianceRequest, FullComplianceReport, VisaRequirementResponse, VisaResolveRequest};
use crate::visa_matrix::resolve_visa;

async fn health() -> Json<Value> {
    Json(json!({
        "status": "ok",
        "service": "bordermath-compliance-engine",
        "language": "rust",
        "version": env!("CARGO_PKG_VERSION")
    }))
}

async fn handle_evaluate(
    Json(payload): Json<EvaluateComplianceRequest>,
) -> Json<FullComplianceReport> {
    Json(evaluate_compliance(&payload))
}

async fn handle_visa_resolve(
    Json(payload): Json<VisaResolveRequest>,
) -> Json<VisaRequirementResponse> {
    Json(resolve_visa(&payload))
}

#[tokio::main]
async fn main() {
    tracing_subscriber::fmt()
        .with_env_filter(EnvFilter::try_from_default_env().unwrap_or_else(|_| "info".into()))
        .init();

    let protected = Router::new()
        .route("/v1/compliance/evaluate", post(handle_evaluate))
        .route("/v1/visa/resolve", post(handle_visa_resolve))
        .layer(middleware::from_fn(auth::verify_internal_signature));

    let app = Router::new()
        .route("/health", get(health))
        .merge(protected)
        .layer(TraceLayer::new_for_http());

    let port: u16 = std::env::var("PORT")
        .ok()
        .and_then(|p| p.parse().ok())
        .unwrap_or(8081);

    let addr = SocketAddr::from(([0, 0, 0, 0], port));
    tracing::info!("BorderMath Rust Compliance Engine listening on {}", addr);

    let listener = tokio::net::TcpListener::bind(addr).await.unwrap();
    axum::serve(listener, app).await.unwrap();
}
