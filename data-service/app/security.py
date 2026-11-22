import hashlib
import hmac
from dataclasses import dataclass

from fastapi import HTTPException, Request

from app.config import INTERNAL_SERVICE_SECRET


@dataclass
class RequestContext:
    user_id: str
    tenant_id: str
    role: str
    email: str


def verify_internal_request(request: Request) -> RequestContext:
    user_id = request.headers.get("X-User-ID", "")
    tenant_id = request.headers.get("X-Tenant-ID", "")
    role = request.headers.get("X-Tenant-Role", "member")
    email = request.headers.get("X-User-Email", "")

    if INTERNAL_SERVICE_SECRET:
        ts = request.headers.get("X-Internal-Timestamp", "")
        sig = request.headers.get("X-Internal-Signature", "")
        if not ts or not sig:
            raise HTTPException(status_code=401, detail="Missing internal service signature")
        payload = f"{ts}|{request.method}|{request.url.path}|{user_id}|{tenant_id}|{role}"
        expected = hmac.new(
            INTERNAL_SERVICE_SECRET.encode("utf-8"),
            payload.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(expected, sig):
            raise HTTPException(status_code=401, detail="Invalid internal service signature")

    return RequestContext(user_id=user_id, tenant_id=tenant_id, role=role, email=email)
