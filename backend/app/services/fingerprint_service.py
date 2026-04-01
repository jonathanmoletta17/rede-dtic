from __future__ import annotations

import re
import hashlib
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select, update, insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.asset import Asset, AssetInterface, AssetInterfaceIP, Monitor
from app.models.fingerprint import AssetFingerprint
from app.models.observation import AssetIdentifier, AssetObservation
from app.schemas.identity import AssetIdentitySignals as AssetMatchSignals
from app.schemas.deep_inventory import DeepInventorySignal
from app.services.asset_match_service import AssetMatchService

def utcnow():
    return datetime.now(timezone.utc)

class FingerprintService:
    @staticmethod
    async def ingest_deep_inventory(
        db: AsyncSession,
        signal: DeepInventorySignal,
    ) -> dict[str, Any]:
        """
        Deep ingestion of all available information for any asset type.
        """
        import sys
        import traceback
        import logging
        logger = logging.getLogger(__name__)
        
        try:
            # 1. RESOLVE ASSET IDENTITY
            match = await AssetMatchService.resolve_asset(
                db,
                AssetMatchSignals(
                    primary_ip=signal.primary_ip,
                    mac_address=signal.mac_address,
                    hostname=signal.hostname,
                    source=signal.source,
                    tenant=signal.tenant
                )
            )
            
            asset = match.asset
            if not asset:
                from app.services.asset_service import AssetService
                asset = await AssetService.get_or_create_asset(
                    db,
                    AssetMatchSignals(
                        primary_ip=signal.primary_ip,
                        mac_address=signal.mac_address,
                        hostname=signal.hostname,
                        source=signal.source,
                        tenant=signal.tenant
                    )
                )

            # 2. UPDATE CORE HW/OS INFO
            asset.device_type = signal.device_type or asset.device_type
            asset.manufacturer = signal.manufacturer or asset.manufacturer
            asset.model = signal.model or asset.model
            asset.serial = signal.serial or asset.serial
            asset.cpu = getattr(signal, "cpu", None) or asset.cpu
            asset.ram_gb = getattr(signal, "ram_gb", None) or asset.ram_gb
            asset.os_name = signal.os_name or asset.os_name
            asset.os_version = signal.os_version or asset.os_version
            asset.last_seen = utcnow()
            
            # Merge deep metadata
            meta = asset.full_metadata or {}
            meta.update(signal.attributes or {})
            asset.full_metadata = meta

            # 3. UPSERT PERIPHERALS (Monitors)
            if signal.monitors:
                for m in signal.monitors:
                    serial = m.get("serial")
                    if not serial: continue
                    try:
                        existing_monitor = (await db.execute(
                            select(Monitor).where(Monitor.asset_id == asset.id, Monitor.serial == serial)
                        )).scalar_one_or_none()
                        
                        if not existing_monitor:
                            db.add(Monitor(
                                asset_id=asset.id, 
                                serial=serial, 
                                manufacturer=m.get("manufacturer"), 
                                product_code=m.get("product_code")
                            ))
                        else:
                            existing_monitor.last_seen = utcnow()
                    except Exception:
                        continue

            # 4. REFRESH RISK
            from app.services.risk_service import RiskService
            asset.risk_score = RiskService.calculate_asset_risk(asset)
            
            await db.flush()
            
            return {
                "asset_id": asset.id,
                "status": "success",
                "new_risk_score": asset.risk_score
            }
        except Exception as e:
            err_msg = f"CRITICAL ERROR in ingest_deep_inventory: {str(e)}\n{traceback.format_exc()}"
            sys.stderr.write(err_msg)
            logger.error(err_msg)
            raise e

    @staticmethod
    async def dispatch_due_assets(db: AsyncSession, *, limit_per_protocol: int = 25) -> dict[str, Any]:
        from app.services.snmp_enrichment_service import SNMPEnrichmentService
        from app.services.wmi_enrichment_service import WMIEnrichmentService
        from app.services.glpi_agent_inventory_service import GLPIAgentInventoryService
        from app.database import async_session_maker
        import asyncio

        results: dict[str, Any] = {"snmp": [], "wmi": [], "glpi_agent": []}
        for protocol, collector in (("snmp", SNMPEnrichmentService.collect_asset), ("wmi", WMIEnrichmentService.collect_asset)):
            due = await FingerprintService.list_assets_due_for_protocol(db, protocol=protocol, limit=limit_per_protocol)
            if not due: continue
            semaphore = asyncio.Semaphore(4)
            async def run_one(asset_id: int) -> dict[str, Any]:
                async with semaphore:
                    async with async_session_maker() as worker_db:
                        return await collector(worker_db, asset_id)
            results[protocol] = list(await asyncio.gather(*(run_one(asset.id) for asset, _state in due)))

        tenants = (await db.execute(select(Asset.tenant).where(Asset.tenant.is_not(None)).distinct())).scalars().all()
        for tenant in sorted(filter(None, tenants)):
            async with async_session_maker() as tenant_db:
                results["glpi_agent"].append(await GLPIAgentInventoryService.ingest_tenant(tenant_db, tenant))
        return results

    @staticmethod
    async def revalidate_due_assets(db: AsyncSession, *, limit: int = 200) -> dict[str, Any]:
        from app.models.fingerprint import AssetFingerprint
        due_assets = (await db.execute(select(Asset.id).outerjoin(AssetFingerprint, AssetFingerprint.asset_id == Asset.id).where((AssetFingerprint.id.is_(None)) | (AssetFingerprint.next_revalidate_at.is_(None)) | (AssetFingerprint.next_revalidate_at <= utcnow())).order_by(Asset.id.asc()).limit(limit))).scalars().all()
        processed = [await FingerprintService.refresh_asset_fingerprint(db, int(aid)) for aid in due_assets]
        return {"processed": len(processed)}

    @staticmethod
    async def list_assets_due_for_protocol(db: AsyncSession, protocol: str, limit: int = 100):
        from app.models.asset import AssetCollectionState
        stmt = (
            select(Asset, AssetCollectionState)
            .join(AssetCollectionState, Asset.id == AssetCollectionState.asset_id)
            .where(AssetCollectionState.protocol == protocol)
            .where(AssetCollectionState.eligibility_status == "pending")
            .where(or_(AssetCollectionState.next_retry_at.is_(None), AssetCollectionState.next_retry_at <= utcnow()))
            .order_by(AssetCollectionState.next_retry_at.asc().nullsfirst())
            .limit(limit)
        )
        return (await db.execute(stmt)).all()

    @staticmethod
    async def refresh_asset_fingerprint(db: AsyncSession, asset_id: int):
        # Placeholder for classification logic
        return {"asset_id": asset_id, "status": "classified"}

    @staticmethod
    async def ensure_collection_state_for_asset(db: AsyncSession, asset: Asset, commit: bool = True):
        # Placeholder for ensuring collection state
        pass

    @staticmethod
    async def backfill_existing_assets(db: AsyncSession):
        pass

    @staticmethod
    async def upsert_attribute_fact(db: AsyncSession, **kwargs):
        pass
