import asyncio
import hashlib
import hmac
import sys
import time
import types
from pathlib import Path

import httpx
import pytest
from fastapi import HTTPException
from starlette.requests import Request

DATA_SERVICE_DIR = Path(__file__).resolve().parents[1]
if str(DATA_SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(DATA_SERVICE_DIR))

from app import config, fx_and_regs, security  # noqa: E402


def _make_request(method: str, path: str, headers: dict[str, str]) -> Request:
    scope = {
        "type": "http",
        "method": method,
        "path": path,
        "headers": [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in headers.items()],
    }
    return Request(scope)


def _sign(secret: str, ts: str, method: str, path: str, user_id: str, tenant_id: str, role: str) -> str:
    payload = f"{ts}|{method}|{path}|{user_id}|{tenant_id}|{role}"
    return hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


def test_has_min_role_enforces_hierarchy():
    assert security.has_min_role("owner", "admin") is True
    assert security.has_min_role("admin", "member") is True
    assert security.has_min_role("viewer", "member") is False
    assert security.has_min_role("superadmin", "viewer") is False


def test_verify_internal_request_fail_closed_and_signature_checks(monkeypatch):
    monkeypatch.setattr(security, "INTERNAL_SERVICE_SECRET", "")
    with pytest.raises(HTTPException) as exc:
        security.verify_internal_request(_make_request("GET", "/api/trips", {}))
    assert exc.value.status_code == 503

    secret = "test-shared-secret"
    monkeypatch.setattr(security, "INTERNAL_SERVICE_SECRET", secret)

    with pytest.raises(HTTPException) as exc:
        security.verify_internal_request(_make_request("GET", "/api/trips", {}))
    assert exc.value.status_code == 401

    stale_ts = str(int(time.time()) - 999)
    stale_sig = _sign(secret, stale_ts, "GET", "/api/trips", "u1", "t1", "member")
    with pytest.raises(HTTPException) as exc:
        security.verify_internal_request(
            _make_request(
                "GET",
                "/api/trips",
                {
                    "X-User-ID": "u1",
                    "X-Tenant-ID": "t1",
                    "X-Tenant-Role": "member",
                    "X-Internal-Timestamp": stale_ts,
                    "X-Internal-Signature": stale_sig,
                },
            )
        )
    assert exc.value.status_code == 401

    now_ts = str(int(time.time()))
    bad_role_sig = _sign(secret, now_ts, "GET", "/api/trips", "u1", "t1", "root")
    with pytest.raises(HTTPException) as exc:
        security.verify_internal_request(
            _make_request(
                "GET",
                "/api/trips",
                {
                    "X-User-ID": "u1",
                    "X-Tenant-ID": "t1",
                    "X-Tenant-Role": "root",
                    "X-Internal-Timestamp": now_ts,
                    "X-Internal-Signature": bad_role_sig,
                },
            )
        )
    assert exc.value.status_code == 403

    valid_sig = _sign(secret, now_ts, "GET", "/api/trips", "u1", "t1", "admin")
    ctx = security.verify_internal_request(
        _make_request(
            "GET",
            "/api/trips",
            {
                "X-User-ID": "u1",
                "X-Tenant-ID": "t1",
                "X-Tenant-Role": "admin",
                "X-User-Email": "admin@example.test",
                "X-Internal-Timestamp": now_ts,
                "X-Internal-Signature": valid_sig,
            },
        )
    )
    assert ctx.user_id == "u1"
    assert ctx.tenant_id == "t1"
    assert ctx.role == "admin"


def test_fx_cache_preserves_last_good_live_rates_on_outage(monkeypatch):
    cached_rates = [{"code": "USD", "rate": 1.0, "name": "US Dollar", "symbol": "$"}]
    monkeypatch.setitem(fx_and_regs._fx_cache, "ts", time.time() - 9999)
    monkeypatch.setitem(fx_and_regs._fx_cache, "rates", cached_rates)
    monkeypatch.setitem(fx_and_regs._fx_cache, "source", "open.er-api.com")
    monkeypatch.setitem(fx_and_regs._fx_cache, "stale", False)

    class FailingClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url):
            raise httpx.ConnectError("offline")

    monkeypatch.setattr(httpx, "AsyncClient", FailingClient)
    result = asyncio.run(fx_and_regs.get_fx_rates())
    assert result["source"] == "open.er-api.com"
    assert result["stale"] is True
    assert result["rates"] == cached_rates
