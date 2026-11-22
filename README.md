# BorderMath Backend (Rust Compliance Engine + Python Multi-Tenant Data Service)

Polyglot backend repository for the **BorderMath** global mobility platform.

## Services

### 1. Rust Compliance & Visa Math Engine (`compliance-engine/`, Port `8081`)
- Built with **Rust + Axum + Tokio + Chrono**.
- Exact **Schengen 90/180 rolling-window** math with configurable safety buffer (default 2-day buffer -> 88/90).
- **Tax Residency 183-day** statutory threshold detection per country & calendar year.
- Single-stay country limit checks, passport 6-month / custom-threshold validity checks, stored visa coverage checks, and multi-citizenship optimal visa resolution.
- Zero-trust HMAC-SHA256 internal signature verification.

### 2. Python FastAPI Multi-Tenant Data, Vault & Intelligence Service (`data-service/`, Port `8082`)
- Built with **Python 3.13 + FastAPI + SQLAlchemy 2 + Pydantic v2**.
- Strict `tenant_id` isolation across all tables: `tenants`, `users`, `tenant_memberships`, `user_profiles`, `trips`, `itinerary_legs`, `visas`, `visa_applications`, `vault_documents`, `audit_logs`.
- SQLite default for zero-config local runs; PostgreSQL production-ready via `DATABASE_URL`.
- Tenant-isolated Document Vault with SHA-256 integrity hashing and CSV export.
- Live FX currency rates (cached from `open.er-api.com` with offline fallback) and 2026 Regulation Change feed.

## Local Development

### Python Data Service
```bash
cd data-service
python -m venv .venv
.venv/Scripts/activate  # or source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8082
```

### Rust Compliance Engine
```bash
cd compliance-engine
cargo test
cargo run
```
