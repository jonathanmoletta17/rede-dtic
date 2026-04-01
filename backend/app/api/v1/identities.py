from fastapi import APIRouter, Depends, HTTPException, Query
from datetime import datetime, timedelta
from typing import Literal
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.models.security import Event
from app.services.identity_service import IdentityService
from app.services.identity_canonical_service import IdentityCanonicalService
from app.schemas.identity import IdentityOut

from app.models.identity import Identity

router = APIRouter()

@router.get("", response_model=list[IdentityOut])
async def list_identities(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    mode: Literal["canonical", "raw"] = Query("canonical"),
    db: AsyncSession = Depends(get_db)
):
    if mode == "raw":
        result = await db.execute(
            select(Identity)
            .order_by(Identity.display_name.asc(), Identity.username.asc())
            .offset(skip).limit(limit)
        )
        identities = result.scalars().all()
        return [
            {
                "id": i.id,
                "username": i.username,
                "display_name": i.display_name,
                "dn": i.dn,
                "is_active": i.is_active,
                "risk_score": i.risk_score,
                "tenant": i.tenant,
                "glpi_id": i.glpi_id,
                "contexts": [i.tenant.lower()] if i.tenant else [],
                "context_count": 1 if i.tenant else 0,
                "primary_context": i.tenant.lower() if i.tenant else None,
                "glpi_ids_by_context": ({i.tenant.lower(): i.glpi_id} if i.tenant else {}),
                "active_conflict": False,
                "display_name_conflict": False,
            }
            for i in identities
        ]

    identities = await IdentityCanonicalService.list_canonical_identities(db)
    identities.sort(
        key=lambda item: (
            (item.get("display_name") or item.get("username") or "").lower(),
            (item.get("username") or "").lower(),
        )
    )
    paginated = identities[skip : skip + limit]
    return [
        {
            "id": i["id"],
            "username": i["username"],
            "display_name": i.get("display_name"),
            "dn": i.get("dn"),
            "is_active": i.get("is_active"),
            "risk_score": i.get("risk_score"),
            "tenant": i.get("tenant"),
            "glpi_id": i.get("glpi_id"),
            "contexts": i.get("contexts", []),
            "context_count": i.get("context_count", 0),
            "primary_context": i.get("primary_context"),
            "glpi_ids_by_context": i.get("glpi_ids_by_context", {}),
            "active_conflict": i.get("active_conflict", False),
            "display_name_conflict": i.get("display_name_conflict", False),
        }
        for i in paginated
    ]

@router.get("/{username}", response_model=IdentityOut)
async def get_identity(
    username: str,
    tenant: str | None = Query(None),
    mode: Literal["canonical", "raw"] = Query("canonical"),
    db: AsyncSession = Depends(get_db),
):
    if mode == "canonical":
        identity = await IdentityCanonicalService.get_canonical_identity(db, username)
        if not identity:
            raise HTTPException(status_code=404, detail="Identity not found")
        return {
            "id": identity["id"],
            "username": identity["username"],
            "display_name": identity.get("display_name"),
            "dn": identity.get("dn"),
            "is_active": identity.get("is_active"),
            "risk_score": identity.get("risk_score"),
            "admin_count": identity.get("admin_count"),
            "last_logon_timestamp": identity.get("last_logon_timestamp"),
            "tenant": identity.get("tenant"),
            "glpi_id": identity.get("glpi_id"),
            "contexts": identity.get("contexts", []),
            "context_count": identity.get("context_count", 0),
            "primary_context": identity.get("primary_context"),
            "glpi_ids_by_context": identity.get("glpi_ids_by_context", {}),
            "active_conflict": identity.get("active_conflict", False),
            "display_name_conflict": identity.get("display_name_conflict", False),
        }

    identity = await IdentityService.get_by_username(db, username, tenant=tenant)
    if not identity:
        raise HTTPException(status_code=404, detail="Identity not found")
    return {
        "id": identity.id, "username": identity.username,
        "display_name": identity.display_name, "dn": identity.dn,
        "is_active": identity.is_active, "risk_score": identity.risk_score,
        "admin_count": identity.admin_count,
        "last_logon_timestamp": identity.last_logon_timestamp,
        "tenant": identity.tenant,
        "glpi_id": identity.glpi_id,
        "contexts": [identity.tenant.lower()] if identity.tenant else [],
        "context_count": 1 if identity.tenant else 0,
        "primary_context": identity.tenant.lower() if identity.tenant else None,
        "glpi_ids_by_context": ({identity.tenant.lower(): identity.glpi_id} if identity.tenant else {}),
        "active_conflict": False,
        "display_name_conflict": False,
    }


@router.get("/{username}/full-profile", response_model=dict)
async def get_full_profile(
    username: str,
    tenant: str | None = Query(None),
    mode: Literal["canonical", "raw"] = Query("canonical"),
    db: AsyncSession = Depends(get_db),
):
    if mode == "canonical":
        profile = await IdentityCanonicalService.get_full_profile(db, username)
    else:
        profile = await IdentityService.get_full_profile(db, username, tenant=tenant)
    if not profile:
        raise HTTPException(status_code=404, detail="Identity profile not found")
    return profile


@router.get("/{username}/auth-timeline", response_model=dict)
async def get_auth_timeline(
    username: str,
    hours: int = Query(24, ge=1, le=168),
    limit: int = Query(5000, ge=1, le=5000),
    db: AsyncSession = Depends(get_db),
):
    since = datetime.utcnow() - timedelta(hours=hours)
    result = await db.execute(
        select(Event)
        .where(
            Event.subject_id == username,
            Event.timestamp >= since,
            Event.event_type.in_(["failed_logon", "logon_success", "logoff", "screen_lock", "screen_unlock", "account_lockout"]),
        )
        .order_by(Event.timestamp.desc())
        .limit(limit)
    )
    events = result.scalars().all()
    items = [
        {
            "timestamp": e.timestamp.isoformat() if e.timestamp else None,
            "event_type": e.event_type,
            "object_id": e.object_id,
            "source": e.source,
            "severity": e.severity,
            "details": e.details,
        }
        for e in events
    ]
    return {"username": username, "since": since.isoformat(), "items": items}
