from fastapi import APIRouter, Depends, HTTPException, Query
from datetime import timedelta
from typing import Optional, Literal
from sqlalchemy import select, or_
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.models.security import Alert, Event
from app.services.alert_service import AlertService
from app.services.asset_online_status_service import AssetOnlineStatusService
from app.schemas.security import AlertOut

router = APIRouter()


@router.get("", response_model=list[AlertOut])
async def list_alerts(
    severity: Optional[str] = Query(None),
    is_resolved: Optional[bool] = Query(None),
    include_resolved: bool = Query(False, description="When true and is_resolved is omitted, returns resolved + unresolved alerts."),
    environment: Literal["prod", "lab", "all"] = Query("prod"),
    limit: int = Query(500, ge=1, le=5000),
    db: AsyncSession = Depends(get_db),
):
    query = select(Alert)
    if severity:
        query = query.where(Alert.severity == severity)
    if is_resolved is not None:
        query = query.where(Alert.is_resolved == is_resolved)
    elif not include_resolved:
        query = query.where(Alert.is_resolved == False)

    if environment != "all":
        if environment == "prod":
            query = query.where(or_(Alert.environment == "prod", Alert.environment.is_(None)))
        else:
            query = query.where(Alert.environment == environment)

    result = await db.execute(query.order_by(Alert.created_at.desc()).limit(limit))
    alerts = result.scalars().all()
    asset_ids = [int(a.asset_id) for a in alerts if a.asset_id is not None]
    telemetry_map = await AssetOnlineStatusService.get_last_telemetry_by_asset_id(db, asset_ids)

    items = []
    for a in alerts:
        identity = a.identity
        asset = a.asset
        evidence_rows = []
        if a.created_at:
            evidence_filters = []
            if a.identity_id is not None:
                evidence_filters.append(Event.identity_id == a.identity_id)
            if a.asset_id is not None:
                evidence_filters.append(Event.asset_id == a.asset_id)
            if evidence_filters:
                evidence_rows = (
                    await db.execute(
                        select(Event)
                        .where(
                            or_(*evidence_filters),
                            Event.timestamp >= (a.created_at - timedelta(hours=2)),
                            Event.timestamp <= (a.created_at + timedelta(minutes=10)),
                        )
                        .order_by(Event.timestamp.desc())
                        .limit(15)
                    )
                ).scalars().all()

        evidence_refs = [int(e.id) for e in evidence_rows if e.id is not None]
        source_type = evidence_rows[0].source if evidence_rows else None
        sensor_id = None
        if evidence_rows:
            first_raw = evidence_rows[0].raw_data if isinstance(evidence_rows[0].raw_data, dict) else {}
            sensor_id = first_raw.get("sensor_id")

        items.append({
            "id": a.id,
            "severity": (a.severity or "").upper(),
            "title": a.title,
            "description": a.description,
            "created_at": a.created_at,
            "is_resolved": a.is_resolved,
            "environment": a.environment or "prod",
            "identity_id": a.identity_id,
            "asset_id": a.asset_id,
            "identity_tenant": getattr(identity, "tenant", None) if identity else None,
            "asset_tenant": getattr(asset, "tenant", None) if asset else None,
            "username": getattr(identity, "username", None) if identity else None,
            "display_name": getattr(identity, "display_name", None) if identity else None,
            "asset_name": getattr(asset, "name", None) if asset else None,
            "online_status": None,
            "last_telemetry_at": None,
            "source_type": source_type,
            "sensor_id": sensor_id,
            "evidence_refs": evidence_refs,
        })

        if a.asset_id is not None:
            last_telemetry_at = telemetry_map.get(int(a.asset_id))
            items[-1]["last_telemetry_at"] = last_telemetry_at
            items[-1]["online_status"] = AssetOnlineStatusService.get_online_status(last_telemetry_at)
    return items


@router.put("/{alert_id}/resolve", response_model=dict)
async def resolve_alert(alert_id: int, db: AsyncSession = Depends(get_db)):
    success = await AlertService.resolve_alert(db, alert_id)
    if not success:
        raise HTTPException(status_code=404, detail="Alert not found")
    return {"status": "success"}
