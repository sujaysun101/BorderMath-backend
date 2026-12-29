import csv
import hashlib
import io
import json
import re
from datetime import date
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import VAULT_DIR
from app.database import Base, engine, get_db
from app.fx_and_regs import get_fx_rates, get_regulations
from app.models import (
    AuditLog,
    ItineraryLeg,
    Tenant,
    TenantMembership,
    Trip,
    User,
    UserProfile,
    VaultDocument,
    Visa,
    VisaApplication,
    new_id,
)
from app.security import RequestContext, require_role, verify_internal_request

Base.metadata.create_all(bind=engine)

app = FastAPI(title="BorderMath Multi-Tenant Data & Vault Service", version="1.0.0")


# ---- Helpers ----

def _csv_cell(value: object) -> str:
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def _safe_tenant_vault_dir(tenant_id: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", tenant_id or ""):
        raise HTTPException(status_code=400, detail="Invalid tenant identifier")
    base = VAULT_DIR.resolve()
    target = (base / tenant_id).resolve()
    try:
        target.relative_to(base)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid tenant storage path") from exc
    return target


def slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "workspace"
    return f"{base}-{new_id()[:6]}"


def log_audit(
    db: Session,
    tenant_id: str,
    user_id: str,
    user_email: str,
    action: str,
    resource_type: str,
    resource_id: Optional[str] = None,
    metadata: Optional[dict] = None,
):
    if not tenant_id:
        return
    entry = AuditLog(
        tenant_id=tenant_id,
        user_id=user_id,
        user_email=user_email,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        metadata_json=json.dumps(metadata or {}),
    )
    db.add(entry)


def get_or_create_active_trip(db: Session, tenant_id: str, user_id: str) -> Trip:
    trip = (
        db.query(Trip)
        .filter(Trip.tenant_id == tenant_id, Trip.is_active == True)  # noqa: E712
        .first()
    )
    if not trip:
        trip = Trip(tenant_id=tenant_id, user_id=user_id, name="Primary Mobility Plan", is_active=True)
        db.add(trip)
        db.commit()
        db.refresh(trip)
    return trip


def serialize_leg(leg: ItineraryLeg) -> dict:
    return {
        "id": leg.id,
        "trip_id": leg.trip_id,
        "position": leg.position,
        "country_code": leg.country_code,
        "country_name": leg.country_name,
        "entry_date": leg.entry_date.isoformat(),
        "exit_date": leg.exit_date.isoformat(),
        "transport_type": leg.transport_type,
        "is_schengen": leg.is_schengen,
        "visa_requirement": leg.visa_requirement,
        "stay_limit_days": leg.stay_limit_days,
        "estimated_cost": leg.estimated_cost,
        "visa_notes": leg.visa_notes,
    }


def serialize_profile(p: UserProfile) -> dict:
    return {
        "id": p.id,
        "tenant_id": p.tenant_id,
        "user_id": p.user_id,
        "citizenships": json.loads(p.citizenships_json or '["US"]'),
        "residencies": json.loads(p.residencies_json or "[]"),
        "passport_number": p.passport_number,
        "passport_expiry": p.passport_expiry.isoformat() if p.passport_expiry else None,
        "passport_alert_threshold_months": p.passport_alert_threshold_months,
        "passport_copy_doc_id": p.passport_copy_doc_id,
    }


# ---- Health ----

@app.get("/health")
def health():
    return {"status": "ok", "service": "bordermath-data-service", "language": "python"}


# ---- Internal Auth & Multi-Tenant Bootstrap (Called by Go Middleware) ----

class AuthBootstrapRequest(BaseModel):
    azure_oid: Optional[str] = None
    email: str
    display_name: str
    avatar_url: Optional[str] = None
    azure_tenant_id: Optional[str] = None


@app.post("/internal/auth/bootstrap")
def auth_bootstrap(
    payload: AuthBootstrapRequest,
    ctx: RequestContext = Depends(verify_internal_request),
    db: Session = Depends(get_db),
):
    user = None
    if payload.azure_oid:
        user = db.query(User).filter(User.azure_oid == payload.azure_oid).first()
    if not user:
        user = db.query(User).filter(User.email == payload.email.lower()).first()

    if not user:
        user = User(
            azure_oid=payload.azure_oid,
            email=payload.email.lower(),
            display_name=payload.display_name or payload.email.split("@")[0],
            avatar_url=payload.avatar_url,
        )
        db.add(user)
        db.flush()
    else:
        if payload.azure_oid and not user.azure_oid:
            user.azure_oid = payload.azure_oid
        if payload.display_name:
            user.display_name = payload.display_name

    memberships = db.query(TenantMembership).filter(TenantMembership.user_id == user.id).all()
    if not memberships:
        tenant = Tenant(
            name=f"{user.display_name}'s Workspace",
            slug=slugify(user.display_name),
            plan="pro",
            azure_tenant_id=payload.azure_tenant_id,
        )
        db.add(tenant)
        db.flush()
        membership = TenantMembership(tenant_id=tenant.id, user_id=user.id, role="owner", status="active")
        db.add(membership)
        profile = UserProfile(
            tenant_id=tenant.id,
            user_id=user.id,
            citizenships_json='["US"]',
            residencies_json="[]",
            passport_alert_threshold_months=9,
        )
        db.add(profile)
        log_audit(db, tenant.id, user.id, user.email, "tenant.created", "tenant", tenant.id, {"name": tenant.name})
        db.commit()
        memberships = [membership]
    else:
        db.commit()

    tenants_out = []
    for m in memberships:
        t = db.query(Tenant).filter(Tenant.id == m.tenant_id).first()
        if t:
            tenants_out.append({
                "id": t.id,
                "name": t.name,
                "slug": t.slug,
                "plan": t.plan,
                "role": m.role,
                "azure_tenant_id": t.azure_tenant_id,
            })

    return {
        "user": {
            "id": user.id,
            "email": user.email,
            "display_name": user.display_name,
            "avatar_url": user.avatar_url,
            "azure_oid": user.azure_oid,
        },
        "tenants": tenants_out,
    }


@app.get("/internal/tenants/{tenant_id}/membership/{user_id}")
def get_membership(
    tenant_id: str,
    user_id: str,
    ctx: RequestContext = Depends(verify_internal_request),
    db: Session = Depends(get_db),
):
    m = (
        db.query(TenantMembership)
        .filter(TenantMembership.tenant_id == tenant_id, TenantMembership.user_id == user_id)
        .first()
    )
    if not m:
        raise HTTPException(status_code=403, detail="User is not a member of this tenant")
    return {"tenant_id": m.tenant_id, "user_id": m.user_id, "role": m.role, "status": m.status}


# ---- Tenants & Team RBAC ----

class CreateTenantRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    plan: str = "enterprise"


@app.get("/v1/tenants")
def list_tenants(ctx: RequestContext = Depends(verify_internal_request), db: Session = Depends(get_db)):
    memberships = db.query(TenantMembership).filter(TenantMembership.user_id == ctx.user_id).all()
    results = []
    for m in memberships:
        t = db.query(Tenant).filter(Tenant.id == m.tenant_id).first()
        if t:
            member_count = db.query(TenantMembership).filter(TenantMembership.tenant_id == t.id).count()
            results.append({
                "id": t.id,
                "name": t.name,
                "slug": t.slug,
                "plan": t.plan,
                "role": m.role,
                "member_count": member_count,
                "created_at": t.created_at.isoformat(),
            })
    return {"tenants": results}


@app.post("/v1/tenants")
def create_tenant(
    payload: CreateTenantRequest,
    ctx: RequestContext = Depends(verify_internal_request),
    db: Session = Depends(get_db),
):
    tenant = Tenant(name=payload.name.strip(), slug=slugify(payload.name), plan=payload.plan)
    db.add(tenant)
    db.flush()
    membership = TenantMembership(tenant_id=tenant.id, user_id=ctx.user_id, role="owner", status="active")
    db.add(membership)
    profile = UserProfile(
        tenant_id=tenant.id,
        user_id=ctx.user_id,
        citizenships_json='["US"]',
        residencies_json="[]",
        passport_alert_threshold_months=9,
    )
    db.add(profile)
    log_audit(db, tenant.id, ctx.user_id, ctx.email, "tenant.created", "tenant", tenant.id, {"name": tenant.name})
    db.commit()
    return {
        "id": tenant.id,
        "name": tenant.name,
        "slug": tenant.slug,
        "plan": tenant.plan,
        "role": "owner",
        "member_count": 1,
    }


@app.get("/v1/tenants/current/members")
def list_tenant_members(ctx: RequestContext = Depends(verify_internal_request), db: Session = Depends(get_db)):
    rows = (
        db.query(TenantMembership, User)
        .join(User, TenantMembership.user_id == User.id)
        .filter(TenantMembership.tenant_id == ctx.tenant_id)
        .all()
    )
    return {
        "members": [
            {
                "id": m.id,
                "user_id": u.id,
                "email": u.email,
                "display_name": u.display_name,
                "role": m.role,
                "status": m.status,
                "created_at": m.created_at.isoformat(),
            }
            for m, u in rows
        ]
    }


class InviteMemberRequest(BaseModel):
    email: str
    display_name: Optional[str] = None
    role: str = Field(default="member", pattern="^(owner|admin|member|viewer)$")


@app.post("/v1/tenants/current/members")
def invite_member(
    payload: InviteMemberRequest,
    ctx: RequestContext = Depends(verify_internal_request),
    db: Session = Depends(get_db),
):
    require_role(ctx, "admin")
    if payload.role == "owner" and ctx.role != "owner":
        raise HTTPException(status_code=403, detail="Only workspace owners can assign owner role")
    email = payload.email.strip().lower()
    user = db.query(User).filter(User.email == email).first()
    if not user:
        user = User(email=email, display_name=payload.display_name or email.split("@")[0])
        db.add(user)
        db.flush()

    existing = (
        db.query(TenantMembership)
        .filter(TenantMembership.tenant_id == ctx.tenant_id, TenantMembership.user_id == user.id)
        .first()
    )
    if existing:
        existing.role = payload.role
        db.commit()
        return {"id": existing.id, "user_id": user.id, "email": user.email, "display_name": user.display_name, "role": existing.role, "status": existing.status}

    m = TenantMembership(tenant_id=ctx.tenant_id, user_id=user.id, role=payload.role, status="active")
    db.add(m)
    log_audit(db, ctx.tenant_id, ctx.user_id, ctx.email, "member.invited", "membership", m.id, {"email": email, "role": payload.role})
    db.commit()
    return {"id": m.id, "user_id": user.id, "email": user.email, "display_name": user.display_name, "role": m.role, "status": m.status}


class UpdateMemberRoleRequest(BaseModel):
    role: str = Field(pattern="^(owner|admin|member|viewer)$")


@app.patch("/v1/tenants/current/members/{membership_id}")
def update_member_role(
    membership_id: str,
    payload: UpdateMemberRoleRequest,
    ctx: RequestContext = Depends(verify_internal_request),
    db: Session = Depends(get_db),
):
    require_role(ctx, "admin")
    if payload.role == "owner" and ctx.role != "owner":
        raise HTTPException(status_code=403, detail="Only workspace owners can promote to owner")
    m = (
        db.query(TenantMembership)
        .filter(TenantMembership.id == membership_id, TenantMembership.tenant_id == ctx.tenant_id)
        .first()
    )
    if not m:
        raise HTTPException(status_code=404, detail="Membership not found")
    m.role = payload.role
    log_audit(db, ctx.tenant_id, ctx.user_id, ctx.email, "member.role_updated", "membership", m.id, {"role": payload.role})
    db.commit()
    return {"id": m.id, "role": m.role}


@app.delete("/v1/tenants/current/members/{membership_id}")
def remove_member(
    membership_id: str,
    ctx: RequestContext = Depends(verify_internal_request),
    db: Session = Depends(get_db),
):
    require_role(ctx, "admin")
    m = (
        db.query(TenantMembership)
        .filter(TenantMembership.id == membership_id, TenantMembership.tenant_id == ctx.tenant_id)
        .first()
    )
    if not m:
        raise HTTPException(status_code=404, detail="Membership not found")
    if m.user_id == ctx.user_id:
        raise HTTPException(status_code=400, detail="Cannot remove yourself from the workspace")
    db.delete(m)
    log_audit(db, ctx.tenant_id, ctx.user_id, ctx.email, "member.removed", "membership", membership_id)
    db.commit()
    return {"deleted": True}


@app.get("/v1/audit-logs")
def get_audit_logs(
    limit: int = Query(default=50, le=200),
    ctx: RequestContext = Depends(verify_internal_request),
    db: Session = Depends(get_db),
):
    require_role(ctx, "admin")
    logs = (
        db.query(AuditLog)
        .filter(AuditLog.tenant_id == ctx.tenant_id)
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
        .all()
    )
    return {
        "logs": [
            {
                "id": l.id,
                "user_id": l.user_id,
                "user_email": l.user_email,
                "action": l.action,
                "resource_type": l.resource_type,
                "resource_id": l.resource_id,
                "metadata": json.loads(l.metadata_json or "{}"),
                "created_at": l.created_at.isoformat(),
            }
            for l in logs
        ]
    }


# ---- Profile ----

class UpdateProfileRequest(BaseModel):
    citizenships: Optional[list[str]] = None
    residencies: Optional[list[str]] = None
    passport_number: Optional[str] = None
    passport_expiry: Optional[date] = None
    passport_alert_threshold_months: Optional[int] = None
    passport_copy_doc_id: Optional[str] = None


@app.get("/v1/profile")
def get_profile(ctx: RequestContext = Depends(verify_internal_request), db: Session = Depends(get_db)):
    profile = (
        db.query(UserProfile)
        .filter(UserProfile.tenant_id == ctx.tenant_id, UserProfile.user_id == ctx.user_id)
        .first()
    )
    if not profile:
        profile = UserProfile(
            tenant_id=ctx.tenant_id,
            user_id=ctx.user_id,
            citizenships_json='["US"]',
            residencies_json="[]",
            passport_alert_threshold_months=9,
        )
        db.add(profile)
        db.commit()
        db.refresh(profile)
    return serialize_profile(profile)


@app.put("/v1/profile")
def update_profile(
    payload: UpdateProfileRequest,
    ctx: RequestContext = Depends(verify_internal_request),
    db: Session = Depends(get_db),
):
    profile = (
        db.query(UserProfile)
        .filter(UserProfile.tenant_id == ctx.tenant_id, UserProfile.user_id == ctx.user_id)
        .first()
    )
    if not profile:
        profile = UserProfile(tenant_id=ctx.tenant_id, user_id=ctx.user_id)
        db.add(profile)

    if payload.citizenships is not None:
        profile.citizenships_json = json.dumps(payload.citizenships)
    if payload.residencies is not None:
        profile.residencies_json = json.dumps(payload.residencies)
    if payload.passport_number is not None:
        profile.passport_number = payload.passport_number
    if payload.passport_expiry is not None:
        profile.passport_expiry = payload.passport_expiry
    if payload.passport_alert_threshold_months is not None:
        profile.passport_alert_threshold_months = payload.passport_alert_threshold_months
    if payload.passport_copy_doc_id is not None:
        profile.passport_copy_doc_id = payload.passport_copy_doc_id

    log_audit(db, ctx.tenant_id, ctx.user_id, ctx.email, "profile.updated", "profile", profile.id)
    db.commit()
    db.refresh(profile)
    return serialize_profile(profile)


# ---- Itinerary ----

class CreateLegRequest(BaseModel):
    country_code: str
    country_name: str
    entry_date: date
    exit_date: date
    transport_type: str = "air"
    is_schengen: bool = False
    visa_requirement: Optional[str] = None
    stay_limit_days: Optional[int] = 90
    estimated_cost: Optional[float] = 0.0
    visa_notes: Optional[str] = None


class UpdateLegRequest(BaseModel):
    country_code: Optional[str] = None
    country_name: Optional[str] = None
    entry_date: Optional[date] = None
    exit_date: Optional[date] = None
    transport_type: Optional[str] = None
    is_schengen: Optional[bool] = None
    visa_requirement: Optional[str] = None
    stay_limit_days: Optional[int] = None
    estimated_cost: Optional[float] = None
    visa_notes: Optional[str] = None


@app.get("/v1/itinerary")
def list_itinerary(ctx: RequestContext = Depends(verify_internal_request), db: Session = Depends(get_db)):
    trip = get_or_create_active_trip(db, ctx.tenant_id, ctx.user_id)
    legs = (
        db.query(ItineraryLeg)
        .filter(ItineraryLeg.tenant_id == ctx.tenant_id, ItineraryLeg.trip_id == trip.id)
        .order_by(ItineraryLeg.position.asc(), ItineraryLeg.entry_date.asc())
        .all()
    )
    return {"trip_id": trip.id, "trip_name": trip.name, "legs": [serialize_leg(l) for l in legs]}


@app.post("/v1/itinerary")
def add_leg(
    payload: CreateLegRequest,
    ctx: RequestContext = Depends(verify_internal_request),
    db: Session = Depends(get_db),
):
    trip = get_or_create_active_trip(db, ctx.tenant_id, ctx.user_id)
    max_pos = (
        db.query(ItineraryLeg)
        .filter(ItineraryLeg.tenant_id == ctx.tenant_id, ItineraryLeg.trip_id == trip.id)
        .count()
    )
    leg = ItineraryLeg(
        tenant_id=ctx.tenant_id,
        trip_id=trip.id,
        position=max_pos,
        country_code=payload.country_code.upper(),
        country_name=payload.country_name,
        entry_date=payload.entry_date,
        exit_date=payload.exit_date,
        transport_type=payload.transport_type,
        is_schengen=payload.is_schengen,
        visa_requirement=payload.visa_requirement,
        stay_limit_days=payload.stay_limit_days,
        estimated_cost=payload.estimated_cost,
        visa_notes=payload.visa_notes,
    )
    db.add(leg)
    log_audit(db, ctx.tenant_id, ctx.user_id, ctx.email, "itinerary.leg_added", "itinerary_leg", leg.id, {"country": leg.country_code})
    db.commit()
    db.refresh(leg)
    return serialize_leg(leg)


@app.patch("/v1/itinerary/{leg_id}")
def update_leg(
    leg_id: str,
    payload: UpdateLegRequest,
    ctx: RequestContext = Depends(verify_internal_request),
    db: Session = Depends(get_db),
):
    leg = (
        db.query(ItineraryLeg)
        .filter(ItineraryLeg.id == leg_id, ItineraryLeg.tenant_id == ctx.tenant_id)
        .first()
    )
    if not leg:
        raise HTTPException(status_code=404, detail="Itinerary leg not found")

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(leg, field, value)

    log_audit(db, ctx.tenant_id, ctx.user_id, ctx.email, "itinerary.leg_updated", "itinerary_leg", leg.id)
    db.commit()
    db.refresh(leg)
    return serialize_leg(leg)


@app.delete("/v1/itinerary/{leg_id}")
def delete_leg(
    leg_id: str,
    ctx: RequestContext = Depends(verify_internal_request),
    db: Session = Depends(get_db),
):
    leg = (
        db.query(ItineraryLeg)
        .filter(ItineraryLeg.id == leg_id, ItineraryLeg.tenant_id == ctx.tenant_id)
        .first()
    )
    if not leg:
        raise HTTPException(status_code=404, detail="Itinerary leg not found")
    db.delete(leg)
    log_audit(db, ctx.tenant_id, ctx.user_id, ctx.email, "itinerary.leg_deleted", "itinerary_leg", leg_id)
    db.commit()
    return {"deleted": True}


class ReorderRequest(BaseModel):
    leg_ids: list[str]


@app.put("/v1/itinerary/reorder")
def reorder_legs(
    payload: ReorderRequest,
    ctx: RequestContext = Depends(verify_internal_request),
    db: Session = Depends(get_db),
):
    for idx, lid in enumerate(payload.leg_ids):
        leg = (
            db.query(ItineraryLeg)
            .filter(ItineraryLeg.id == lid, ItineraryLeg.tenant_id == ctx.tenant_id)
            .first()
        )
        if leg:
            leg.position = idx
    db.commit()
    return {"reordered": True}


# ---- Visas & Applications ----

class CreateVisaRequest(BaseModel):
    country_code: str
    visa_type: str
    expiry_date: date
    document_id: Optional[str] = None
    notes: Optional[str] = None


@app.get("/v1/visas")
def list_visas(ctx: RequestContext = Depends(verify_internal_request), db: Session = Depends(get_db)):
    rows = db.query(Visa).filter(Visa.tenant_id == ctx.tenant_id).order_by(Visa.expiry_date.asc()).all()
    return {
        "visas": [
            {
                "id": v.id,
                "country_code": v.country_code,
                "visa_type": v.visa_type,
                "expiry_date": v.expiry_date.isoformat(),
                "document_id": v.document_id,
                "notes": v.notes,
            }
            for v in rows
        ]
    }


@app.post("/v1/visas")
def create_visa(
    payload: CreateVisaRequest,
    ctx: RequestContext = Depends(verify_internal_request),
    db: Session = Depends(get_db),
):
    v = Visa(
        tenant_id=ctx.tenant_id,
        user_id=ctx.user_id,
        country_code=payload.country_code.upper(),
        visa_type=payload.visa_type,
        expiry_date=payload.expiry_date,
        document_id=payload.document_id,
        notes=payload.notes,
    )
    db.add(v)
    log_audit(db, ctx.tenant_id, ctx.user_id, ctx.email, "visa.created", "visa", v.id, {"country": v.country_code})
    db.commit()
    db.refresh(v)
    return {
        "id": v.id,
        "country_code": v.country_code,
        "visa_type": v.visa_type,
        "expiry_date": v.expiry_date.isoformat(),
        "document_id": v.document_id,
        "notes": v.notes,
    }


@app.delete("/v1/visas/{visa_id}")
def delete_visa(
    visa_id: str,
    ctx: RequestContext = Depends(verify_internal_request),
    db: Session = Depends(get_db),
):
    v = db.query(Visa).filter(Visa.id == visa_id, Visa.tenant_id == ctx.tenant_id).first()
    if not v:
        raise HTTPException(status_code=404, detail="Visa not found")
    db.delete(v)
    log_audit(db, ctx.tenant_id, ctx.user_id, ctx.email, "visa.deleted", "visa", visa_id)
    db.commit()
    return {"deleted": True}


class CreateVisaApplicationRequest(BaseModel):
    country_code: str
    visa_type: str
    application_date: date
    expected_decision_date: Optional[date] = None
    status: str = "pending"
    case_number: Optional[str] = None
    notes: Optional[str] = None


class UpdateVisaApplicationRequest(BaseModel):
    status: Optional[str] = None
    expected_decision_date: Optional[date] = None
    case_number: Optional[str] = None
    notes: Optional[str] = None


@app.get("/v1/visa-applications")
def list_visa_applications(ctx: RequestContext = Depends(verify_internal_request), db: Session = Depends(get_db)):
    rows = (
        db.query(VisaApplication)
        .filter(VisaApplication.tenant_id == ctx.tenant_id)
        .order_by(VisaApplication.application_date.desc())
        .all()
    )
    return {
        "applications": [
            {
                "id": a.id,
                "country_code": a.country_code,
                "visa_type": a.visa_type,
                "application_date": a.application_date.isoformat(),
                "expected_decision_date": a.expected_decision_date.isoformat() if a.expected_decision_date else None,
                "status": a.status,
                "case_number": a.case_number,
                "notes": a.notes,
            }
            for a in rows
        ]
    }


@app.post("/v1/visa-applications")
def create_visa_application(
    payload: CreateVisaApplicationRequest,
    ctx: RequestContext = Depends(verify_internal_request),
    db: Session = Depends(get_db),
):
    a = VisaApplication(
        tenant_id=ctx.tenant_id,
        user_id=ctx.user_id,
        country_code=payload.country_code.upper(),
        visa_type=payload.visa_type,
        application_date=payload.application_date,
        expected_decision_date=payload.expected_decision_date,
        status=payload.status,
        case_number=payload.case_number,
        notes=payload.notes,
    )
    db.add(a)
    log_audit(db, ctx.tenant_id, ctx.user_id, ctx.email, "visa_application.created", "visa_application", a.id)
    db.commit()
    db.refresh(a)
    return {
        "id": a.id,
        "country_code": a.country_code,
        "visa_type": a.visa_type,
        "application_date": a.application_date.isoformat(),
        "expected_decision_date": a.expected_decision_date.isoformat() if a.expected_decision_date else None,
        "status": a.status,
        "case_number": a.case_number,
        "notes": a.notes,
    }


@app.patch("/v1/visa-applications/{app_id}")
def update_visa_application(
    app_id: str,
    payload: UpdateVisaApplicationRequest,
    ctx: RequestContext = Depends(verify_internal_request),
    db: Session = Depends(get_db),
):
    a = (
        db.query(VisaApplication)
        .filter(VisaApplication.id == app_id, VisaApplication.tenant_id == ctx.tenant_id)
        .first()
    )
    if not a:
        raise HTTPException(status_code=404, detail="Visa application not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(a, field, value)
    log_audit(db, ctx.tenant_id, ctx.user_id, ctx.email, "visa_application.updated", "visa_application", a.id)
    db.commit()
    db.refresh(a)
    return {
        "id": a.id,
        "country_code": a.country_code,
        "visa_type": a.visa_type,
        "application_date": a.application_date.isoformat(),
        "expected_decision_date": a.expected_decision_date.isoformat() if a.expected_decision_date else None,
        "status": a.status,
        "case_number": a.case_number,
        "notes": a.notes,
    }


@app.delete("/v1/visa-applications/{app_id}")
def delete_visa_application(
    app_id: str,
    ctx: RequestContext = Depends(verify_internal_request),
    db: Session = Depends(get_db),
):
    a = (
        db.query(VisaApplication)
        .filter(VisaApplication.id == app_id, VisaApplication.tenant_id == ctx.tenant_id)
        .first()
    )
    if not a:
        raise HTTPException(status_code=404, detail="Visa application not found")
    db.delete(a)
    db.commit()
    return {"deleted": True}


# ---- Document Vault (Tenant-Isolated Storage) ----

@app.get("/v1/vault/documents")
def list_documents(ctx: RequestContext = Depends(verify_internal_request), db: Session = Depends(get_db)):
    docs = (
        db.query(VaultDocument)
        .filter(VaultDocument.tenant_id == ctx.tenant_id)
        .order_by(VaultDocument.created_at.desc())
        .all()
    )
    return {
        "documents": [
            {
                "id": d.id,
                "filename": d.filename,
                "content_type": d.content_type,
                "size_bytes": d.size_bytes,
                "category": d.category,
                "sha256": d.sha256,
                "created_at": d.created_at.isoformat(),
            }
            for d in docs
        ]
    }


@app.post("/v1/vault/documents")
async def upload_document(
    file: UploadFile = File(...),
    category: str = Form(default="other"),
    ctx: RequestContext = Depends(verify_internal_request),
    db: Session = Depends(get_db),
):
    require_role(ctx, "member")
    content = await file.read()
    if len(content) > 15 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File exceeds 15 MB limit")

    doc_id = new_id()
    safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", file.filename or "document.bin")
    tenant_dir = _safe_tenant_vault_dir(ctx.tenant_id)
    tenant_dir.mkdir(parents=True, exist_ok=True)
    dest = tenant_dir / f"{doc_id}_{safe_name}"
    dest.write_bytes(content)

    sha = hashlib.sha256(content).hexdigest()
    doc = VaultDocument(
        id=doc_id,
        tenant_id=ctx.tenant_id,
        user_id=ctx.user_id,
        filename=file.filename or safe_name,
        content_type=file.content_type or "application/octet-stream",
        size_bytes=len(content),
        category=category,
        storage_path=str(dest),
        sha256=sha,
    )
    db.add(doc)
    log_audit(db, ctx.tenant_id, ctx.user_id, ctx.email, "vault.uploaded", "document", doc.id, {"filename": doc.filename})
    db.commit()
    return {
        "id": doc.id,
        "filename": doc.filename,
        "content_type": doc.content_type,
        "size_bytes": doc.size_bytes,
        "category": doc.category,
        "sha256": doc.sha256,
        "created_at": doc.created_at.isoformat(),
    }


@app.get("/v1/vault/documents/{doc_id}/download")
def download_document(
    doc_id: str,
    ctx: RequestContext = Depends(verify_internal_request),
    db: Session = Depends(get_db),
):
    require_role(ctx, "member")
    doc = (
        db.query(VaultDocument)
        .filter(VaultDocument.id == doc_id, VaultDocument.tenant_id == ctx.tenant_id)
        .first()
    )
    if not doc or not Path(doc.storage_path).exists():
        raise HTTPException(status_code=404, detail="Document not found")
    return FileResponse(path=doc.storage_path, filename=doc.filename, media_type=doc.content_type)


@app.delete("/v1/vault/documents/{doc_id}")
def delete_document(
    doc_id: str,
    ctx: RequestContext = Depends(verify_internal_request),
    db: Session = Depends(get_db),
):
    require_role(ctx, "member")
    doc = (
        db.query(VaultDocument)
        .filter(VaultDocument.id == doc_id, VaultDocument.tenant_id == ctx.tenant_id)
        .first()
    )
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    p = Path(doc.storage_path)
    if p.exists():
        p.unlink(missing_ok=True)
    db.delete(doc)
    log_audit(db, ctx.tenant_id, ctx.user_id, ctx.email, "vault.deleted", "document", doc_id)
    db.commit()
    return {"deleted": True}


@app.get("/v1/vault/export.csv")
def export_vault_csv(ctx: RequestContext = Depends(verify_internal_request), db: Session = Depends(get_db)):
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["RecordType", "Country", "TitleOrType", "DateOrExpiry", "StatusOrNumber", "Notes"])

    profile = (
        db.query(UserProfile)
        .filter(UserProfile.tenant_id == ctx.tenant_id, UserProfile.user_id == ctx.user_id)
        .first()
    )
    if profile:
        writer.writerow([
            "Passport",
            _csv_cell(",".join(json.loads(profile.citizenships_json or "[]"))),
            "Primary Passport",
            _csv_cell(profile.passport_expiry.isoformat() if profile.passport_expiry else ""),
            _csv_cell(profile.passport_number or ""),
            _csv_cell(f"Alert threshold: {profile.passport_alert_threshold_months}m"),
        ])

    for v in db.query(Visa).filter(Visa.tenant_id == ctx.tenant_id).all():
        writer.writerow(["Visa", _csv_cell(v.country_code), _csv_cell(v.visa_type), _csv_cell(v.expiry_date.isoformat()), "Active", _csv_cell(v.notes or "")])

    for a in db.query(VisaApplication).filter(VisaApplication.tenant_id == ctx.tenant_id).all():
        writer.writerow([
            "VisaApplication",
            _csv_cell(a.country_code),
            _csv_cell(a.visa_type),
            _csv_cell(a.application_date.isoformat()),
            _csv_cell(f"{a.status} ({a.case_number or 'N/A'})"),
            _csv_cell(a.notes or ""),
        ])

    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=bordermath-vault-export.csv"},
    )


# ---- FX & Regulations ----

@app.get("/v1/fx/rates")
async def fx_rates(ctx: RequestContext = Depends(verify_internal_request)):
    return await get_fx_rates()


@app.get("/v1/regulations")
def regulations(
    citizenships: Optional[str] = Query(default=None),
    ctx: RequestContext = Depends(verify_internal_request),
    db: Session = Depends(get_db),
):
    cit_list: list[str] = []
    if citizenships:
        cit_list = [c.strip().upper() for c in citizenships.split(",") if c.strip()]
    else:
        profile = (
            db.query(UserProfile)
            .filter(UserProfile.tenant_id == ctx.tenant_id, UserProfile.user_id == ctx.user_id)
            .first()
        )
        if profile:
            cit_list = json.loads(profile.citizenships_json or "[]")
    return {"regulations": get_regulations(cit_list)}
