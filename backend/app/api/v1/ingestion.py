from fastapi import APIRouter, Depends
from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.models.asset import Asset, AssetInterface, AssetInterfaceIP
from app.schemas.observation import (
    DhcpLeaseObservationIn,
    DnsObservationIn,
    FlowObservationIn,
    AuthObservationIn,
    ObservationBatchResult,
)
from app.services.observation_ingest_service import ObservationIngestService

router = APIRouter()


class AssetPayload(BaseModel):
    ip: str
    hostname: Optional[str] = None
    os_name: Optional[str] = None
    mac_address: Optional[str] = None
    device_type: Optional[str] = None
    manufacturer: Optional[str] = None
    is_online: bool = True


class AssetHunterIngestSchema(BaseModel):
    scan_id: int
    timestamp: str
    source: str
    assets: List[AssetPayload]


@router.post("/observations/flow", response_model=ObservationBatchResult)
async def ingest_flow_observations(
    payload: list[FlowObservationIn],
    db: AsyncSession = Depends(get_db),
):
    return await ObservationIngestService.ingest_flow_batch(db, payload)


@router.post("/observations/dhcp", response_model=ObservationBatchResult)
async def ingest_dhcp_observations(
    payload: list[DhcpLeaseObservationIn],
    db: AsyncSession = Depends(get_db),
):
    return await ObservationIngestService.ingest_dhcp_batch(db, payload)


@router.post("/observations/dns", response_model=ObservationBatchResult)
async def ingest_dns_observations(
    payload: list[DnsObservationIn],
    db: AsyncSession = Depends(get_db),
):
    return await ObservationIngestService.ingest_dns_batch(db, payload)


@router.post("/observations/auth", response_model=ObservationBatchResult)
async def ingest_auth_observations(
    payload: list[AuthObservationIn],
    db: AsyncSession = Depends(get_db),
):
    return await ObservationIngestService.ingest_auth_batch(db, payload)


@router.post("/seed-auth-test")
async def seed_auth_test(db: AsyncSession = Depends(get_db)):
    payload = [
        AuthObservationIn(
            source_type="auth",
            source_system="seeder",
            observed_at=datetime.utcnow(),
            username="suporte.final",
            auth_event_type="account_locked",
            reason="Seeded test lockout",
            tenant="dtic",
            ip_address="1.1.1.1"
        )
    ]
    return await ObservationIngestService.ingest_auth_batch(db, payload)


from app.schemas.deep_inventory import DeepInventorySignal
from app.services.fingerprint_service import FingerprintService

...
@router.post("/deep", response_model=dict)
async def ingest_deep_asset_data(
    signal: DeepInventorySignal,
    db: AsyncSession = Depends(get_db),
):
    """
    Complete, deep ingestion of all available information for any host.
    Supports peripherals, deep attributes, and hardware specs.
    """
    result = await FingerprintService.ingest_deep_inventory(db, signal)
    await db.commit()
    return result


@router.post("/asset-hunter", response_model=dict)
async def ingest_asset_hunter_data(payload: AssetHunterIngestSchema, db: AsyncSession = Depends(get_db)):
    processed = 0
    new_assets = 0
    updated_assets = 0

    for item in payload.assets:
        asset = None

        if item.hostname:
            asset = (await db.execute(
                select(Asset).where(Asset.name == item.hostname)
            )).scalar_one_or_none()

        if not asset and item.ip:
            ip_obj = (await db.execute(
                select(AssetInterfaceIP).where(AssetInterfaceIP.ip == item.ip)
            )).scalar_one_or_none()
            if ip_obj:
                iface = (await db.execute(
                    select(AssetInterface).where(AssetInterface.id == ip_obj.interface_id)
                )).scalar_one_or_none()
                if iface:
                    asset = (await db.execute(
                        select(Asset).where(Asset.id == iface.asset_id)
                    )).scalar_one_or_none()

        if asset:
            if item.os_name and not asset.os_name:
                asset.os_name = item.os_name
            if item.manufacturer and not asset.manufacturer:
                asset.manufacturer = item.manufacturer
            asset.last_seen = datetime.utcnow()
            asset.is_online = True
            updated_assets += 1
        else:
            asset = Asset(
                name=item.hostname or f"Unknown-AH-{item.ip}",
                ip=item.ip,
                hostname=item.hostname,
                os_name=item.os_name,
                mac_address=item.mac_address,
                device_type=item.device_type or "unknown",
                manufacturer=item.manufacturer,
                is_online=item.is_online,
                discovery_method="asset_hunter_webhook",
                first_seen=datetime.utcnow(),
                last_seen=datetime.utcnow(),
            )
            db.add(asset)
            await db.flush()

            if item.mac_address or item.ip:
                interface = AssetInterface(asset_id=asset.id, mac_address=item.mac_address)
                db.add(interface)
                await db.flush()
                if item.ip:
                    db.add(AssetInterfaceIP(interface_id=interface.id, ip=item.ip))

            new_assets += 1
        processed += 1

    await db.commit()
    return {
        "status": "success",
        "processed": processed,
        "new_assets": new_assets,
        "updated_assets": updated_assets,
    }
