-- Standalone PostgreSQL 17 migration for BorderMath-backend data-service.
-- Enforces role checks and composite tenant-scoped indexes matching app/models.py.

CREATE INDEX IF NOT EXISTS idx_memberships_tenant_role_status
    ON tenant_memberships (tenant_id, role, status);

CREATE INDEX IF NOT EXISTS idx_trips_tenant_user_active
    ON trips (tenant_id, user_id, is_active);

CREATE INDEX IF NOT EXISTS idx_itinerary_legs_tenant_trip_dates
    ON itinerary_legs (tenant_id, trip_id, entry_date, exit_date);

CREATE INDEX IF NOT EXISTS idx_visas_tenant_expiry
    ON visas (tenant_id, expiry_date);

CREATE INDEX IF NOT EXISTS idx_visa_apps_tenant_status
    ON visa_applications (tenant_id, status, expected_decision_date);

CREATE INDEX IF NOT EXISTS idx_vault_docs_tenant_category_created
    ON vault_documents (tenant_id, category, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_audit_logs_tenant_created
    ON audit_logs (tenant_id, created_at DESC);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'chk_tenant_memberships_role'
    ) THEN
        ALTER TABLE tenant_memberships
            ADD CONSTRAINT chk_tenant_memberships_role
            CHECK (role IN ('owner', 'admin', 'member', 'viewer'));
    END IF;
END $$;
