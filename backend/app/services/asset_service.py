import time
from sqlalchemy import select, or_
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.asset import Asset, AssetInterface, AssetInterfaceIP
from app.services.asset_online_status_service import AssetOnlineStatusService
from app.services.product_scope_service import ProductScopeService


from app.schemas.identity import AssetIdentitySignals as AssetMatchSignals
from app.services.asset_match_service import AssetMatchService

class AssetService:
    @staticmethod
    async def get_or_create_asset(
        db: AsyncSession,
        signals: AssetMatchSignals,
    ) -> Asset:
        """
        Unified factory for asset creation and reconciliation.
        Ensures consistency in how assets enter the system.
        """
        match = await AssetMatchService.resolve_asset(db, signals)
        
        if match.asset:
            return match.asset
            
        # Standard creation logic
        asset = Asset(
            ip=str(signals.primary_ip) if signals.primary_ip else None,
            mac_address=str(signals.mac_address) if signals.mac_address else None,
            hostname=signals.hostname,
            name=signals.hostname or f"Unknown-{signals.primary_ip or 'NoIP'}",
            tenant=signals.tenant,
            source=signals.source,
            discovery_method="auto_discovery",
            is_online=True
        )
        db.add(asset)
        await db.flush()
        return asset

    @staticmethod
    async def get_by_name(db: AsyncSession, name: str):
        result = await db.execute(
            select(Asset).where(Asset.name == name)
        )
        return result.scalar_one_or_none()

    @staticmethod
    async def get_by_id(db: AsyncSession, asset_id: int):
        result = await db.execute(
            select(Asset).where(Asset.id == asset_id)
        )
        return result.scalar_one_or_none()

    @staticmethod
    async def search_assets(db: AsyncSession, query: str, limit: int = 50):
        like = f"%{query}%"
        result = await db.execute(
            select(Asset)
            .where(*ProductScopeService.product_asset_filters(Asset))
            .where(
                or_(
                    Asset.name.ilike(like),
                    Asset.hostname.ilike(like),
                    Asset.ip.ilike(like),
                    Asset.serial.ilike(like),
                    Asset.glpi_user.ilike(like),
                )
            )
            .order_by(Asset.last_seen.desc())
            .limit(limit)
        )
        rows = result.scalars().all()
        telemetry_map = await AssetOnlineStatusService.get_last_telemetry_by_asset_id(
            db, [asset.id for asset in rows]
        )
        payload = []
        for asset in rows:
            item = {
                "id": asset.id,
                "name": asset.name,
                "hostname": asset.hostname,
                "ip": asset.ip,
                "os_name": asset.os_name,
                "device_type": asset.device_type,
                "is_online": bool(asset.is_online),
                "glpi_user": asset.glpi_user,
            }
            AssetOnlineStatusService.enrich_asset_payload(item, telemetry_map.get(int(asset.id)))
            payload.append(item)
        return payload

    @staticmethod
    async def get_full_profile(db: AsyncSession, asset: Asset, *, environment: str = "prod"):
        """Build a 360 profile for an asset with inferences."""
        from app.models.correlation import ObservedSession, Correlation
        from app.models.security import Alert
        from app.models.identity import Identity
        from app.models.asset import Monitor
        from app.models.software import Software
        from app.models.ticket import Ticket
        from app.services.fingerprint_service import FingerprintService

        # Network interfaces
        interfaces = (await db.execute(
            select(AssetInterface).where(AssetInterface.asset_id == asset.id)
        )).scalars().all()

        network = []
        for iface in interfaces:
            ips_result = (await db.execute(
                select(AssetInterfaceIP).where(AssetInterfaceIP.interface_id == iface.id)
            )).scalars().all()
            ip_str = ", ".join(sorted(set(ip.ip for ip in ips_result if ip.ip)))
            network.append({
                "ip_address": ip_str,
                "port_name": iface.name,
                "mac_address": iface.mac_address,
            })

        # Sessions
        sessions_result = (await db.execute(
            select(ObservedSession, Identity)
            .outerjoin(Identity, Identity.id == ObservedSession.identity_id)
            .where(ObservedSession.asset_id == asset.id)
        )).all()
        sessions = [
            {
                "discovery_method": s.discovery_method,
                "last_seen": s.last_seen,
                "first_seen": s.first_seen,
                "username": getattr(i, "username", None),
                "display_name": getattr(i, "display_name", None),
            }
            for s, i in sessions_result
        ]

        # Alerts
        alerts_result = (await db.execute(
            select(Alert).where(Alert.asset_id == asset.id).order_by(Alert.created_at.desc()).limit(20)
        )).scalars().all()
        alerts = [
            {
                "title": a.title,
                "severity": a.severity,
                "description": a.description,
                "created_at": a.created_at,
            }
            for a in alerts_result
        ]

        # Monitors
        monitors_result = (await db.execute(
            select(Monitor).where(Monitor.asset_id == asset.id)
        )).scalars().all()
        monitors = [
            {
                "serial": m.serial,
                "manufacturer": m.manufacturer,
                "product_code": m.product_code,
                "first_seen": m.first_seen,
            }
            for m in monitors_result
        ]

        # Softwares
        softwares_result = (await db.execute(
            select(Software).where(Software.asset_id == asset.id).order_by(Software.name)
        )).scalars().all()
        softwares = [
            {
                "name": s.name,
                "version": s.version,
                "publisher": s.publisher,
            }
            for s in softwares_result
        ]

        # Tickets
        tickets_result = (await db.execute(
            select(Ticket).where(Ticket.asset_id == asset.id).order_by(Ticket.date_creation.desc().nullslast()).limit(20)
        )).scalars().all()
        tickets = [
            {
                "id": t.id,
                "glpi_id": t.glpi_id,
                "title": t.title,
                "status": t.status,
                "date_creation": t.date_creation,
                "date_solved": t.date_solved,
            }
            for t in tickets_result
        ]

        # Inferences
        inferences = []
        if asset.antivirus_name and not asset.antivirus_is_active:
            inferences.append({
                "severity": "critical",
                "label": "Antivírus inativo",
                "detail": f"{asset.antivirus_name} reportado, mas desativado",
            })

        try:
            st = int(asset.storage_total or 0)
            sf = int(asset.storage_free or 0)
            if st > 0 and sf >= 0 and (sf / st) < 0.05:
                inferences.append({
                    "severity": "warning",
                    "label": "Baixo espaço em disco",
                    "detail": f"Storage livre abaixo de 5% (free={sf}, total={st})",
                })
        except Exception:
            pass

        if asset.ad_last_logon:
            days_inactive = (int(time.time()) - int(asset.ad_last_logon)) // 86400
            if days_inactive > 90:
                inferences.append({
                    "severity": "warning",
                    "label": "Máquina inativa no domínio",
                    "detail": f"Sem logon no AD há {days_inactive} dias",
                })

        telemetry_map = await AssetOnlineStatusService.get_last_telemetry_by_asset_id(
            db,
            [asset.id],
            environment=environment,
        )
        last_telemetry_at = telemetry_map.get(int(asset.id))

        payload = {
            "asset": {
                "id": asset.id,
                "name": asset.name,
                "hostname": asset.hostname,
                "ip": asset.ip,
                "os_name": asset.os_name,
                "serial": asset.serial,
                "glpi_user": asset.glpi_user,
                "glpi_id": asset.glpi_id,
                "device_type": asset.device_type,
                "manufacturer": asset.manufacturer,
                "model": asset.model,
                "cpu": asset.cpu,
                "ram_gb": asset.ram_gb,
                "storage_total": asset.storage_total,
                "storage_free": asset.storage_free,
                "has_antivirus": asset.has_antivirus,
                "antivirus_name": asset.antivirus_name,
                "antivirus_is_active": asset.antivirus_is_active,
                "is_online": asset.is_online,
                "mac_address": asset.mac_address,
                "ad_last_logon": asset.ad_last_logon,
                "discovery_method": asset.discovery_method,
                "first_seen": asset.first_seen,
                "last_seen": asset.last_seen,
            },
            "network": network,
            "sessions": sessions,
            "alerts": alerts,
            "monitors": monitors,
            "softwares": softwares,
            "tickets": tickets,
            "inferences": inferences,
            **(await FingerprintService.get_asset_fingerprint(db, asset.id)),
        }
        AssetOnlineStatusService.enrich_asset_payload(payload["asset"], last_telemetry_at)
        return payload
