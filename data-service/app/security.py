import hashlib
import hmac
import time
from dataclasses import dataclass

from fastapi import HTTPException, Request

from app.config import INTERNAL_SERVICE_SECRET

ROLE_RANK = {
    "viewer": 1,
    "member": 2,
    "admin": 3,
    "owner": 4,
}

MAX_SIGNATURE_AGE_SECONDS = 300


@dataclass
class RequestContext:
    user_id: str
    tenant_id: str
    role: str
    email: str


def has_min_role(actual_role: str, required_role: str) -> bool:
    if actual_role not in ROLE_RANK or required_role not in ROLE_RANK:
        return False
    return ROLE_RANK[actual_role] >= ROLE_RANK[required_role]


def require_role(ctx: RequestContext, min_role: str) -> None:
    if not has_min_role(ctx.role, min_role):
        raise HTTPException(
            status_code=403,
            detail=f"Insufficient workspace role; requires {min_role}",
        )


def verify_internal_request(request: Request) -> RequestContext:
    if not INTERNAL_SERVICE_SECRET:
        raise HTTPException(
            status_code=503,
            detail="Internal service authentication is not configured",
        )

    user_id = request.headers.get("X-User-ID", "")
    tenant_id = request.headers.get("X-Tenant-ID", "")
    role = request.headers.get("X-Tenant-Role", "viewer").strip().lower()
    email = request.headers.get("X-User-Email", "")

    ts = request.headers.get("X-Internal-Timestamp", "")
    sig = request.headers.get("X-Internal-Signature", "")
    if not ts or not sig:
        raise HTTPException(status_code=401, detail="Missing internal service signature")

    try:
        ts_int = int(ts)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail="Invalid internal service timestamp") from exc

    if abs(int(time.time()) - ts_int) > MAX_SIGNATURE_AGE_SECONDS:
        raise HTTPException(status_code=401, detail="Expired internal service signature")

    if role not in ROLE_RANK:
        raise HTTPException(status_code=403, detail="Unknown workspace role")

    payload = f"{ts}|{request.method}|{request.url.path}|{user_id}|{tenant_id}|{role}"
    expected = hmac.new(
        INTERNAL_SERVICE_SECRET.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(expected, sig):
        raise HTTPException(status_code=401, detail="Invalid internal service signature")

    return RequestContext(user_id=user_id, tenant_id=tenant_id, role=role, email=email)
