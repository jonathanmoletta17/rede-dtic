from datetime import datetime, timedelta, timezone
import time
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.asset import Asset
from app.models.correlation import Correlation
from app.models.identity import Identity
from app.models.security import Event
from app.schemas.identity import IdentityMetricsResponse
from app.schemas.fingerprint import CollectionHealthResponse, FingerprintCoverageResponse
from app.schemas.scan import MetricsSummary
from app.services.fingerprint_service import FingerprintService
from app.services.identity_canonical_service import IdentityCanonicalService
from app.services.product_scope_service import ProductQualityService, ProductScopeService

router = APIRouter()


@router.get("/summary", response_model=MetricsSummary)
async def get_metrics_summary(db: AsyncSession = Depends(get_db)):
    total_identities, active_identities = await IdentityCanonicalService.get_canonical_counts(db)
    correlated_identities = await IdentityCanonicalService.get_correlated_active_canonical_count(db)
    asset_filters = ProductScopeService.product_asset_filters(Asset)

    total_assets = (await db.execute(select(func.count(Asset.id)).where(*asset_filters))).scalar() or 0
    correlated_assets = (
        await db.execute(
            select(func.count(Correlation.asset_id.distinct()))
            .join(Asset, Asset.id == Correlation.asset_id)
            .where(*asset_filters)
        )
    ).scalar() or 0

    id_coverage = round((correlated_identities / active_identities * 100) if active_identities > 0 else 0, 1)
    asset_coverage = round((correlated_assets / total_assets * 100) if total_assets > 0 else 0, 1)

    return {
        "identities": {
            "total": total_identities, "active": active_identities,
            "unmapped": max(0, active_identities - correlated_identities),
            "correlated": correlated_identities,
        },
        "assets": {
            "total": total_assets,
            "unmapped": max(0, total_assets - correlated_assets),
            "correlated": correlated_assets,
        },
        "coverage_pct": {"identities": id_coverage, "assets": asset_coverage},
    }


@router.get("/data-quality", response_model=dict)
async def get_data_quality(db: AsyncSession = Depends(get_db)):
    return await ProductQualityService.get_data_quality_summary(db)


@router.get("/service-desk", response_model=dict)
async def get_service_desk(db: AsyncSession = Depends(get_db)):
    return await ProductQualityService.get_service_desk_summary(db)


@router.get("/auth-signals", response_model=dict)
async def get_auth_signals(
    hours: int = Query(24, ge=1, le=168),
    limit_users: int = Query(15, ge=1, le=100),
    limit_events: int = Query(120, ge=1, le=1000),
    db: AsyncSession = Depends(get_db),
):
    return await ProductQualityService.get_auth_signals_summary(
        db,
        hours=hours,
        limit_users=limit_users,
        limit_events=limit_events,
    )


@router.get("/fingerprint-coverage", response_model=FingerprintCoverageResponse)
async def get_fingerprint_coverage(db: AsyncSession = Depends(get_db)):
    return await FingerprintService.get_coverage_metrics(db)


@router.get("/collection-health", response_model=CollectionHealthResponse)
async def get_collection_health(db: AsyncSession = Depends(get_db)):
    return await FingerprintService.get_collection_health(db)


@router.get("/identities", response_model=IdentityMetricsResponse)
async def get_identities_metrics(
    days: Optional[int] = Query(None),
    ou: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    mode: Literal["canonical", "raw"] = Query("canonical"),
    limit: int = Query(500, ge=1, le=5000),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    if mode == "raw":
        query = select(Identity)
        if search:
            like = f"%{search}%"
            query = query.where(
                (Identity.username.ilike(like))
                | (Identity.display_name.ilike(like))
                | (Identity.dn.ilike(like))
            )
        if ou:
            query = query.where(Identity.dn.ilike(f"%OU={ou}%"))
        if days is not None:
            threshold = int(time.time()) - (days * 86400)
            query = query.where(
                (Identity.last_logon_timestamp.is_(None))
                | (Identity.last_logon_timestamp < threshold)
            )

        total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar() or 0
        items = (
            await db.execute(
                query.order_by(Identity.risk_score.desc(), Identity.last_seen.desc().nullslast())
                .offset(offset)
                .limit(limit)
            )
        ).scalars().all()
        normalized_usernames = [
            IdentityCanonicalService.normalize_username(i.username)
            for i in items
            if IdentityCanonicalService.normalize_username(i.username)
        ]
    else:
        canonical_items = await IdentityCanonicalService.list_canonical_identities(
            db, search=search, ou=ou, days=days
        )
        canonical_items.sort(
            key=lambda item: (
                -int(item.get("risk_score") or 0),
                -(
                    item.get("last_seen").replace(tzinfo=timezone.utc).timestamp()
                    if item.get("last_seen")
                    else float("-inf")
                ),
            )
        )
        total = len(canonical_items)
        items = canonical_items[offset : offset + limit]
        normalized_usernames = [
            IdentityCanonicalService.normalize_username(i.get("username"))
            for i in items
            if IdentityCanonicalService.normalize_username(i.get("username"))
        ]

    failed_24h_by_user: dict[str, int] = {}
    last_logon_by_user: dict[str, int] = {}
    if normalized_usernames:
        window_24h = datetime.utcnow() - timedelta(hours=24)
        failed_rows = (
            await db.execute(
                select(func.lower(func.trim(Event.subject_id)), func.count(Event.id))
                .where(
                    Event.event_type == "failed_logon",
                    Event.timestamp >= window_24h,
                    func.lower(func.trim(Event.subject_id)).in_(normalized_usernames),
                )
                .group_by(func.lower(func.trim(Event.subject_id)))
            )
        ).all()
        for subject_id, cnt in failed_rows:
            if subject_id:
                failed_24h_by_user[str(subject_id)] = int(cnt or 0)

        last_rows = (
            await db.execute(
                select(func.lower(func.trim(Event.subject_id)), func.max(Event.timestamp))
                .where(
                    Event.event_type == "logon_success",
                    func.lower(func.trim(Event.subject_id)).in_(normalized_usernames),
                )
                .group_by(func.lower(func.trim(Event.subject_id)))
            )
        ).all()
        for subject_id, ts in last_rows:
            if subject_id and ts:
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
                last_logon_by_user[str(subject_id)] = int(ts.timestamp())

    if mode == "raw":
        payload_items = []
        for i in items:
            normalized = IdentityCanonicalService.normalize_username(i.username)
            payload_items.append(
                {
                    "tenant": i.tenant,
                    "username": i.username,
                    "display_name": i.display_name,
                    "dn": i.dn,
                    "is_active": i.is_active,
                    "last_logon_timestamp": i.last_logon_timestamp,
                    "siem_last_logon_ts": last_logon_by_user.get(normalized),
                    "risk_score": i.risk_score,
                    "is_service_account": i.is_service_account,
                    "bad_pwd_count": i.bad_pwd_count,
                    "siem_failed_logon_24h": failed_24h_by_user.get(normalized, 0),
                    "contexts": [i.tenant.lower()] if i.tenant else [],
                    "context_count": 1 if i.tenant else 0,
                    "primary_context": (i.tenant.lower() if i.tenant else None),
                    "glpi_ids_by_context": ({i.tenant.lower(): i.glpi_id} if i.tenant else {}),
                    "active_conflict": False,
                    "display_name_conflict": False,
                }
            )
        return {"items": payload_items, "total": total, "limit": limit, "offset": offset}

    payload_items = []
    for item in items:
        normalized = IdentityCanonicalService.normalize_username(item.get("username"))
        payload_items.append(
            {
                "tenant": item.get("tenant"),
                "username": item.get("username"),
                "display_name": item.get("display_name"),
                "dn": item.get("dn"),
                "is_active": bool(item.get("is_active")),
                "last_logon_timestamp": item.get("last_logon_timestamp"),
                "siem_last_logon_ts": last_logon_by_user.get(normalized),
                "risk_score": int(item.get("risk_score") or 0),
                "is_service_account": bool(item.get("is_service_account")),
                "bad_pwd_count": int(item.get("bad_pwd_count") or 0),
                "siem_failed_logon_24h": failed_24h_by_user.get(normalized, 0),
                "contexts": item.get("contexts", []),
                "context_count": int(item.get("context_count") or 0),
                "primary_context": item.get("primary_context"),
                "glpi_ids_by_context": item.get("glpi_ids_by_context", {}),
                "active_conflict": bool(item.get("active_conflict")),
                "display_name_conflict": bool(item.get("display_name_conflict")),
            }
        )
    return {"items": payload_items, "total": total, "limit": limit, "offset": offset}
