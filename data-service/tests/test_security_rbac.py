import hashlib
import hmac
import importlib
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

DATA_SERVICE_DIR = Path(__file__).resolve().parents[1] / "data-service"
if str(DATA_SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(DATA_SERVICE_DIR))

from app import security  # noqa: E402


def _make_request(method: str, path: str, headers: dict[str, str]):
    return SimpleNamespace(
        method=method,
        url=SimpleNamespace(path=path),
        headers=headers,
    )


def _sign(secret: str, ts: str, method: str, path: str, user_id: str, tenant_id: str, role: str) -> str:
    payload = f"{ts}|{method}|{path}|{user_id}|{tenant_id}|{role}"
    return hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


class TestInternalAuthAndRBAC(unittest.TestCase):
    def test_has_min_role_fail_closed(self):
        self.assertFalse(security.has_min_role("unknown", "unknown"))
        self.assertFalse(security.has_min_role("", ""))
        self.assertFalse(security.has_min_role("member", "bogus"))
        self.assertFalse(security.has_min_role("viewer", "admin"))
        self.assertTrue(security.has_min_role("admin", "member"))
        self.assertTrue(security.has_min_role("owner", "admin"))

    def test_require_role_raises_403_for_viewer(self):
        ctx = security.RequestContext(user_id="u1", tenant_id="t1", role="viewer", email="v@example.com")
        with self.assertRaises(HTTPException) as cm:
            security.require_role(ctx, "admin")
        self.assertEqual(cm.exception.status_code, 403)

    def test_missing_internal_secret_fails_closed(self):
        with patch.object(security, "INTERNAL_SERVICE_SECRET", ""):
            req = _make_request("GET", "/v1/tenants", {})
            with self.assertRaises(HTTPException) as cm:
                security.verify_internal_request(req)
            self.assertEqual(cm.exception.status_code, 503)

    def test_expired_timestamp_rejected(self):
        secret = "test-secret-123"
        old_ts = str(int(time.time()) - 600)
        sig = _sign(secret, old_ts, "GET", "/v1/tenants", "u1", "t1", "viewer")
        req = _make_request("GET", "/v1/tenants", {
            "X-User-ID": "u1",
            "X-Tenant-ID": "t1",
            "X-Tenant-Role": "viewer",
            "X-Internal-Timestamp": old_ts,
            "X-Internal-Signature": sig,
        })
        with patch.object(security, "INTERNAL_SERVICE_SECRET", secret):
            with self.assertRaises(HTTPException) as cm:
                security.verify_internal_request(req)
            self.assertEqual(cm.exception.status_code, 401)

    def test_valid_signed_request_defaults_to_viewer(self):
        secret = "test-secret-123"
        ts = str(int(time.time()))
        sig = _sign(secret, ts, "GET", "/v1/tenants", "u1", "t1", "viewer")
        req = _make_request("GET", "/v1/tenants", {
            "X-User-ID": "u1",
            "X-Tenant-ID": "t1",
            "X-Internal-Timestamp": ts,
            "X-Internal-Signature": sig,
        })
        with patch.object(security, "INTERNAL_SERVICE_SECRET", secret):
            ctx = security.verify_internal_request(req)
        self.assertEqual(ctx.role, "viewer")

    def test_unknown_role_rejected_even_with_valid_signature(self):
        secret = "test-secret-123"
        ts = str(int(time.time()))
        sig = _sign(secret, ts, "GET", "/v1/tenants", "u1", "t1", "superadmin")
        req = _make_request("GET", "/v1/tenants", {
            "X-User-ID": "u1",
            "X-Tenant-ID": "t1",
            "X-Tenant-Role": "superadmin",
            "X-Internal-Timestamp": ts,
            "X-Internal-Signature": sig,
        })
        with patch.object(security, "INTERNAL_SERVICE_SECRET", secret):
            with self.assertRaises(HTTPException) as cm:
                security.verify_internal_request(req)
            self.assertEqual(cm.exception.status_code, 403)


if __name__ == "__main__":
    unittest.main()
