from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.services.identity_service import IdentityService
from app.services.identity_canonical_service import IdentityCanonicalService
from app.services.asset_service import AssetService

router = APIRouter()


@router.get("", response_model=dict)
async def global_search(
    q: str = Query(...),
    mode: Literal["canonical", "raw"] = Query("canonical"),
    db: AsyncSession = Depends(get_db),
):
    if mode == "raw":
        identities = await IdentityService.search_identities(db, q)
    else:
        canonical = await IdentityCanonicalService.list_canonical_identities(db, search=q)
        canonical.sort(key=lambda item: (-int(item.get("risk_score") or 0), (item.get("username") or "")))
        identities = [
            {
                "id": item["id"],
                "tenant": item.get("tenant"),
                "username": item.get("username"),
                "display_name": item.get("display_name"),
                "dn": item.get("dn"),
                "is_active": item.get("is_active"),
                "risk_score": item.get("risk_score"),
                "contexts": item.get("contexts", []),
                "context_count": item.get("context_count", 0),
                "primary_context": item.get("primary_context"),
                "glpi_ids_by_context": item.get("glpi_ids_by_context", {}),
                "active_conflict": item.get("active_conflict", False),
                "display_name_conflict": item.get("display_name_conflict", False),
            }
            for item in canonical[:50]
        ]
    assets = await AssetService.search_assets(db, q)
    return {
        "identities": {"count": len(identities), "items": identities},
        "assets": {"count": len(assets), "items": assets},
    }
