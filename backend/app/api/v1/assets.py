from fastapi import APIRouter, Depends, HTTPException, Query
from typing import Literal, Optional
from sqlalchemy import select, func, or_
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.models.asset import Asset
from app.models.fingerprint import AssetFingerprint
from app.services.asset_service import AssetService
from app.services.asset_online_status_service import AssetOnlineStatusService
from app.services.fingerprint_service import FingerprintService
from app.services.product_scope_service import ProductScopeService
from app.schemas.asset import AssetListResponse

router = APIRouter()


async def _load_fingerprint_map(db: AsyncSession, asset_ids: list[int]) -> dict[int, AssetFingerprint]:
    if not asset_ids:
        return {}
    rows = (
        await db.execute(select(AssetFingerprint).where(AssetFingerprint.asset_id.in_(asset_ids)))
    ).scalars().all()
    return {int(item.asset_id): item for item in rows}


@router.get("", response_model=AssetListResponse)
async def list_assets(
    search: Optional[str] = Query(None),
    device_type: Optional[str] = Query(None),
    is_online: Optional[bool] = Query(None),
    online_status: Optional[Literal["online", "offline", "no_telemetry"]] = Query(None),
    environment: Literal["prod", "lab", "all"] = Query("prod"),
    subnet: Optional[str] = Query(None),
    limit: int = Query(500, ge=1, le=5000),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    _ = environment
    operational_environment = "prod"
    query = select(Asset).where(*ProductScopeService.product_asset_filters(Asset))
    if search:
        like = f"%{search}%"
        query = query.where(
            or_(
                Asset.name.ilike(like),
                Asset.hostname.ilike(like),
                Asset.ip.ilike(like),
                Asset.serial.ilike(like),
            )
        )
    if device_type:
        query = query.where(Asset.device_type == device_type)
    if is_online is not None:
        query = query.where(Asset.is_online == is_online)
    if subnet:
        query = query.where(Asset.subnet == subnet)

    if online_status is not None:
        all_rows = (
            await db.execute(query.order_by(Asset.last_seen.desc().nullslast()))
        ).scalars().all()
        telemetry_map = await AssetOnlineStatusService.get_last_telemetry_by_asset_id(
            db,
            [a.id for a in all_rows],
            environment=operational_environment,
        )
        filtered_rows = [
            a
            for a in all_rows
            if AssetOnlineStatusService.get_online_status(telemetry_map.get(int(a.id))) == online_status
        ]
        total = len(filtered_rows)
        rows = filtered_rows[offset : offset + limit]
    else:
        total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar() or 0
        rows = (
            await db.execute(
                query.order_by(Asset.last_seen.desc().nullslast()).offset(offset).limit(limit)
            )
        ).scalars().all()
        telemetry_map = await AssetOnlineStatusService.get_last_telemetry_by_asset_id(
            db,
            [a.id for a in rows],
            environment=operational_environment,
        )
    fingerprint_map = await _load_fingerprint_map(db, [int(a.id) for a in rows])

    items = []
    for asset in rows:
        fingerprint = fingerprint_map.get(int(asset.id))
        payload = {
            "id": asset.id,
            "ip": asset.ip,
            "hostname": asset.hostname,
            "name": asset.name,
            "os_name": asset.os_name,
            "device_type": asset.device_type,
            "is_online": bool(asset.is_online),
            "subnet": asset.subnet,
            "manufacturer": asset.manufacturer,
            "last_seen": asset.last_seen,
            "fingerprint_status": getattr(fingerprint, "fingerprint_status", None),
            "category": getattr(fingerprint, "category", None),
            "subcategory": getattr(fingerprint, "subcategory", None),
            "asset_profile": getattr(fingerprint, "asset_profile", None),
            "criticality": getattr(fingerprint, "criticality", None),
            "classification_confidence": (
                float(fingerprint.classification_confidence)
                if getattr(fingerprint, "classification_confidence", None) is not None
                else None
            ),
            "source_coverage": getattr(fingerprint, "source_coverage_json", None),
        }
        last_telemetry_at = telemetry_map.get(int(asset.id))
        AssetOnlineStatusService.enrich_asset_payload(payload, last_telemetry_at)
        items.append(payload)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/{asset_id}", response_model=dict)
async def get_asset(
    asset_id: int,
    environment: Literal["prod", "lab", "all"] = Query("prod"),
    db: AsyncSession = Depends(get_db),
):
    _ = environment
    operational_environment = "prod"
    asset = await AssetService.get_by_id(db, asset_id)
    if not asset or ProductScopeService.is_synthetic_asset(asset):
        raise HTTPException(status_code=404, detail="Asset not found")
    payload = {
        "id": asset.id, "ip": asset.ip, "hostname": asset.hostname, "name": asset.name,
        "os_name": asset.os_name, "device_type": asset.device_type,
        "is_online": asset.is_online, "serial": asset.serial,
        "manufacturer": asset.manufacturer, "model": asset.model,
        "mac_address": asset.mac_address, "last_seen": asset.last_seen,
    }
    telemetry_map = await AssetOnlineStatusService.get_last_telemetry_by_asset_id(
        db,
        [asset.id],
        environment=operational_environment,
    )
    payload["fingerprint"] = await FingerprintService.get_asset_fingerprint(db, asset.id)
    AssetOnlineStatusService.enrich_asset_payload(payload, telemetry_map.get(int(asset.id)))
    return payload


@router.get("/{asset_id}/full-profile", response_model=dict)
async def get_asset_full_profile(asset_id: int, db: AsyncSession = Depends(get_db)):
    asset = await AssetService.get_by_id(db, asset_id)
    if not asset or ProductScopeService.is_synthetic_asset(asset):
        raise HTTPException(status_code=404, detail="Asset not found")
    return await AssetService.get_full_profile(db, asset, environment="prod")


@router.get("/{asset_id}/fingerprint", response_model=dict)
async def get_asset_fingerprint(asset_id: int, db: AsyncSession = Depends(get_db)):
    asset = await AssetService.get_by_id(db, asset_id)
    if not asset or ProductScopeService.is_synthetic_asset(asset):
        raise HTTPException(status_code=404, detail="Asset not found")
    return await FingerprintService.get_asset_fingerprint(db, asset.id)


@router.post("/{asset_id}/reprocess", response_model=dict)
async def reprocess_asset(asset_id: int, db: AsyncSession = Depends(get_db)):
    asset = await AssetService.get_by_id(db, asset_id)
    if not asset or ProductScopeService.is_synthetic_asset(asset):
        raise HTTPException(status_code=404, detail="Asset not found")
    return await FingerprintService.queue_asset_for_reprocess(db, asset.id)


@router.post("/reprocess-batch", response_model=dict)
async def reprocess_asset_batch(payload: dict | None = None, db: AsyncSession = Depends(get_db)):
    asset_ids = []
    if payload and isinstance(payload.get("asset_ids"), list):
        asset_ids = [int(item) for item in payload.get("asset_ids") if isinstance(item, (int, str))]
    return await FingerprintService.queue_batch_for_reprocess(db, asset_ids or None)
