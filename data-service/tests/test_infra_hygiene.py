import pathlib
import unittest


class TestBorderMathInfraHygiene(unittest.TestCase):
    def setUp(self) -> None:
        self.root = pathlib.Path(__file__).resolve().parent.parent.parent

    def test_env_example_uses_empty_placeholders(self) -> None:
        env_path = self.root / "data-service" / ".env.example"
        for raw in env_path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            key, val = line.split("=", 1)
            self.assertEqual(val, "", f"{key} must stay empty in .env.example")

    def test_dockerfile_runs_non_root_with_healthcheck(self) -> None:
        text = (self.root / "data-service" / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("USER appuser", text)
        self.assertIn("HEALTHCHECK", text)
        self.assertIn("AS builder", text)

    def test_migration_covers_tenant_indexes_and_role_check(self) -> None:
        sql = (self.root / "data-service" / "migrations" / "001_tenant_audit_indexes.sql").read_text(encoding="utf-8")
        for expected in (
            "idx_memberships_tenant_role_status",
            "idx_trips_tenant_user_active",
            "idx_audit_logs_tenant_created",
            "chk_tenant_memberships_role",
        ):
            self.assertIn(expected, sql)

    def test_k6_smoke_exists(self) -> None:
        k6 = (self.root / "loadtest" / "k6_smoke.js").read_text(encoding="utf-8")
        self.assertIn("http_req_failed", k6)


if __name__ == "__main__":
    unittest.main()
