use axum::{
    extract::Request,
    http::StatusCode,
    middleware::Next,
    response::Response,
};
use hmac::{Hmac, Mac};
use sha2::Sha256;

type HmacSha256 = Hmac<Sha256>;

/// Verifies HMAC-SHA256 internal service signature sent by the Go Middleware Gateway.
/// Header format:
///   X-Internal-Timestamp: unix seconds
///   X-Internal-Signature: hex(HMAC-SHA256(secret, "{ts}|{method}|{path}|{user_id}|{tenant_id}|{role}"))
pub async fn verify_internal_signature(req: Request, next: Next) -> Result<Response, StatusCode> {
    let secret = std::env::var("INTERNAL_SERVICE_SECRET").unwrap_or_default();
    if secret.is_empty() {
        return Ok(next.run(req).await);
    }

    let headers = req.headers();
    let ts = headers
        .get("X-Internal-Timestamp")
        .and_then(|v| v.to_str().ok())
        .unwrap_or("");
    let sig = headers
        .get("X-Internal-Signature")
        .and_then(|v| v.to_str().ok())
        .unwrap_or("");
    let user_id = headers
        .get("X-User-ID")
        .and_then(|v| v.to_str().ok())
        .unwrap_or("");
    let tenant_id = headers
        .get("X-Tenant-ID")
        .and_then(|v| v.to_str().ok())
        .unwrap_or("");
    let role = headers
        .get("X-Tenant-Role")
        .and_then(|v| v.to_str().ok())
        .unwrap_or("");

    if ts.is_empty() || sig.is_empty() {
        return Err(StatusCode::UNAUTHORIZED);
    }

    let payload = format!(
        "{}|{}|{}|{}|{}|{}",
        ts,
        req.method().as_str(),
        req.uri().path(),
        user_id,
        tenant_id,
        role
    );

    let mut mac =
        HmacSha256::new_from_slice(secret.as_bytes()).map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?;
    mac.update(payload.as_bytes());
    let expected = hex::encode(mac.finalize().into_bytes());

    if expected != sig {
        return Err(StatusCode::UNAUTHORIZED);
    }

    Ok(next.run(req).await)
}
