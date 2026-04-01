from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.services.correlation_service import CorrelationService
from app.services.asset_online_status_service import AssetOnlineStatusService
from app.services.identity_canonical_service import IdentityCanonicalService

router = APIRouter()


@router.get("/mismatches", response_model=dict)
async def get_mismatches(
    mode: Literal["canonical", "raw"] = Query("canonical"),
    db: AsyncSession = Depends(get_db),
):
    users, assets = await CorrelationService.get_orphans(db)
    telemetry_map = await AssetOnlineStatusService.get_last_telemetry_by_asset_id(
        db, [asset.id for asset in assets]
    )

    if mode == "canonical":
        orphan_identities = await IdentityCanonicalService.get_active_orphan_canonical_identities(db)
        active_users_without_assets = [
            {
                "id": item["id"],
                "tenant": item.get("tenant"),
                "username": item.get("username"),
                "dn": item.get("dn"),
                "display_name": item.get("display_name"),
                "last_logon_timestamp": item.get("last_logon_timestamp"),
                "contexts": item.get("contexts", []),
                "context_count": item.get("context_count", 0),
                "primary_context": item.get("primary_context"),
                "glpi_ids_by_context": item.get("glpi_ids_by_context", {}),
                "active_conflict": item.get("active_conflict", False),
                "display_name_conflict": item.get("display_name_conflict", False),
            }
            for item in orphan_identities
        ]
    else:
        active_users_without_assets = [
            {
                "id": u.id,
                "tenant": u.tenant,
                "username": u.username,
                "dn": u.dn,
                "display_name": u.display_name,
                "last_logon_timestamp": u.last_logon_timestamp,
                "contexts": [u.tenant.lower()] if u.tenant else [],
                "context_count": 1 if u.tenant else 0,
                "primary_context": u.tenant.lower() if u.tenant else None,
                "glpi_ids_by_context": ({u.tenant.lower(): u.glpi_id} if u.tenant else {}),
                "active_conflict": False,
                "display_name_conflict": False,
            }
            for u in users
        ]

    assets_without_identities = []
    for asset in assets:
        payload = {
            "id": asset.id,
            "name": asset.name,
            "serial": asset.serial,
            "ip": asset.ip,
            "glpi_user": asset.glpi_user,
            "os_name": asset.os_name,
            "is_online": bool(asset.is_online),
        }
        AssetOnlineStatusService.enrich_asset_payload(payload, telemetry_map.get(int(asset.id)))
        assets_without_identities.append(payload)

    return {
        "active_users_without_assets": active_users_without_assets,
        "assets_without_identities": assets_without_identities,
    }
