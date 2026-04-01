from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.glpi_mysql import GLPIMySQLConnector
from app.models.asset import Asset, Monitor
from app.models.observation import AssetInventoryEndpoint, AssetInventoryGLPI
from app.models.software import Software
from app.models.ticket import Ticket
from app.services.fingerprint_service import FingerprintService, ProtocolStateUpdate, normalize_hostname, normalize_text, utcnow


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    if hasattr(value, "isoformat"):
        try:
            return value.isoformat()
        except Exception:
            return str(value)
    return value


class GLPIAgentInventoryService:
    @staticmethod
    async def ingest_tenant(
        db: AsyncSession,
        tenant: str,
        *,
        asset_ids: list[int] | None = None,
    ) -> dict[str, Any]:
        connector = GLPIMySQLConnector(tenant)
        agents = await connector.fetch_agents()
        computers = await connector.fetch_computers()
        computer_by_id = {int(item["id"]): item for item in computers if item.get("id")}

        query = select(Asset).where(Asset.tenant == tenant)
        if asset_ids:
            query = query.where(Asset.id.in_(asset_ids))
        assets = (await db.execute(query)).scalars().all()
        asset_by_glpi = {int(asset.glpi_id): asset for asset in assets if asset.glpi_id is not None}

        monitor_counts = {
            int(asset_id): int(count or 0)
            for asset_id, count in (
                await db.execute(
                    select(Monitor.asset_id, func.count(Monitor.id)).group_by(Monitor.asset_id)  # type: ignore[name-defined]
                )
            ).all()
        }
        software_counts = {
            int(asset_id): int(count or 0)
            for asset_id, count in (
                await db.execute(
                    select(Software.asset_id, func.count(Software.id)).group_by(Software.asset_id)  # type: ignore[name-defined]
                )
            ).all()
        }
        ticket_counts = {
            int(asset_id): int(count or 0)
            for asset_id, count in (
                await db.execute(
                    select(Ticket.asset_id, func.count(Ticket.id)).where(Ticket.asset_id.is_not(None)).group_by(Ticket.asset_id)  # type: ignore[name-defined]
                )
            ).all()
        }

        processed = 0
        skipped = 0
        source_system = f"glpi_agent_{tenant}"
        run = await FingerprintService.create_collection_run(
            db,
            job_type="glpi_agent_ingest",
            scope=tenant,
            asset_count=len(agents),
            metrics_json={"tenant": tenant},
        )
        for agent in agents:
            glpi_id = agent.get("items_id")
            if not glpi_id or int(glpi_id) not in asset_by_glpi:
                skipped += 1
                continue
            asset = asset_by_glpi[int(glpi_id)]
            computer = computer_by_id.get(int(glpi_id), {})

            glpi_stmt = insert(AssetInventoryGLPI).values(
                asset_id=asset.id,
                tenant=tenant,
                glpi_id=int(glpi_id),
                entity_id=asset.entity_id,
                location_id=asset.location_id,
                assigned_user=asset.glpi_user,
                contact=asset.contact,
                status_id=asset.status_id,
                os_name=computer.get("operating_system") or asset.os_name,
                manufacturer=computer.get("manufacturer") or asset.manufacturer,
                model=computer.get("device_type_name") or asset.model,
                software_count=software_counts.get(asset.id, 0),
                monitor_count=monitor_counts.get(asset.id, 0),
                ticket_count=ticket_counts.get(asset.id, 0),
                last_glpi_sync=utcnow(),
                raw_ref={"agent": _json_safe(agent), "computer": _json_safe(computer)},
            )
            glpi_stmt = glpi_stmt.on_conflict_do_update(
                constraint="uq_asset_inventory_glpi_asset_tenant",
                set_={
                    "assigned_user": glpi_stmt.excluded.assigned_user,
                    "contact": glpi_stmt.excluded.contact,
                    "status_id": glpi_stmt.excluded.status_id,
                    "os_name": glpi_stmt.excluded.os_name,
                    "manufacturer": glpi_stmt.excluded.manufacturer,
                    "model": glpi_stmt.excluded.model,
                    "software_count": glpi_stmt.excluded.software_count,
                    "monitor_count": glpi_stmt.excluded.monitor_count,
                    "ticket_count": glpi_stmt.excluded.ticket_count,
                    "last_glpi_sync": glpi_stmt.excluded.last_glpi_sync,
                    "raw_ref": glpi_stmt.excluded.raw_ref,
                },
            )
            await db.execute(glpi_stmt)

            endpoint_stmt = insert(AssetInventoryEndpoint).values(
                asset_id=asset.id,
                source_system=source_system,
                environment="prod",
                tenant=tenant,
                site=None,
                segment=asset.subnet,
                agent_id=str(agent.get("deviceid") or agent.get("id")),
                hostname=normalize_hostname(asset.hostname or computer.get("name")),
                fqdn=None,
                os_name=computer.get("operating_system") or asset.os_name,
                os_version=asset.os_version,
                manufacturer=computer.get("manufacturer") or asset.manufacturer,
                model=computer.get("device_type_name") or asset.model,
                serial=computer.get("serial") or asset.serial,
                bios_serial=asset.bios_serial,
                cpu=asset.cpu,
                ram_gb=asset.ram_gb,
                storage_total=asset.storage_total,
                storage_free=asset.storage_free,
                antivirus_name=asset.antivirus_name,
                antivirus_status="active" if asset.antivirus_is_active else ("installed" if asset.antivirus_name else None),
                software_count=software_counts.get(asset.id, 0),
                last_inventory_at=agent.get("last_contact"),
                last_heartbeat_at=agent.get("last_contact"),
                raw_ref={"agent": _json_safe(agent)},
            )
            endpoint_stmt = endpoint_stmt.on_conflict_do_update(
                constraint="uq_asset_inventory_endpoint_asset_source",
                set_={
                    "agent_id": endpoint_stmt.excluded.agent_id,
                    "hostname": endpoint_stmt.excluded.hostname,
                    "os_name": endpoint_stmt.excluded.os_name,
                    "os_version": endpoint_stmt.excluded.os_version,
                    "manufacturer": endpoint_stmt.excluded.manufacturer,
                    "model": endpoint_stmt.excluded.model,
                    "serial": endpoint_stmt.excluded.serial,
                    "bios_serial": endpoint_stmt.excluded.bios_serial,
                    "cpu": endpoint_stmt.excluded.cpu,
                    "ram_gb": endpoint_stmt.excluded.ram_gb,
                    "storage_total": endpoint_stmt.excluded.storage_total,
                    "storage_free": endpoint_stmt.excluded.storage_free,
                    "antivirus_name": endpoint_stmt.excluded.antivirus_name,
                    "antivirus_status": endpoint_stmt.excluded.antivirus_status,
                    "software_count": endpoint_stmt.excluded.software_count,
                    "last_inventory_at": endpoint_stmt.excluded.last_inventory_at,
                    "last_heartbeat_at": endpoint_stmt.excluded.last_heartbeat_at,
                    "raw_ref": endpoint_stmt.excluded.raw_ref,
                },
            )
            await db.execute(endpoint_stmt)

            await FingerprintService.upsert_identifier(
                db,
                asset_id=asset.id,
                identifier_type="hostname",
                identifier_value_normalized=normalize_hostname(asset.hostname or computer.get("name")),
                source_type="inventory",
                source_system=source_system,
                confidence_score=90,
                metadata_json={"tenant": tenant},
            )
            await FingerprintService.upsert_identifier(
                db,
                asset_id=asset.id,
                identifier_type="serial",
                identifier_value_normalized=normalize_text(computer.get("serial") or asset.serial),
                source_type="inventory",
                source_system=source_system,
                confidence_score=90,
                metadata_json={"tenant": tenant},
            )
            await FingerprintService.upsert_attribute_fact(
                db,
                asset_id=asset.id,
                namespace="glpi_agent",
                attribute_key="version",
                attribute_value=agent.get("version"),
                normalized_value=normalize_text(agent.get("version")),
                source_system=source_system,
                source_type="glpi_agent",
                source_record_uid=str(agent.get("id")),
                confidence_score=90,
                collected_at=agent.get("last_contact"),
            )
            await FingerprintService.upsert_attribute_fact(
                db,
                asset_id=asset.id,
                namespace="glpi_agent",
                attribute_key="tag",
                attribute_value=agent.get("tag"),
                normalized_value=normalize_text(agent.get("tag")),
                source_system=source_system,
                source_type="glpi_agent",
                source_record_uid=str(agent.get("id")),
                confidence_score=90,
                collected_at=agent.get("last_contact"),
            )
            await FingerprintService.record_collection_state(
                db,
                ProtocolStateUpdate(
                    asset_id=asset.id,
                    protocol="glpi_agent",
                    eligibility_status="success",
                    poll_interval_seconds=3600 if asset.device_type in {"server", "switch", "router"} else 21600,
                    last_attempt_at=utcnow(),
                    last_success_at=agent.get("last_contact") or utcnow(),
                    failure_count=0,
                    next_retry_at=utcnow(),
                    last_error=None,
                    last_confidence=90.0,
                    extra_state_json={"agent_id": agent.get("id"), "deviceid": agent.get("deviceid")},
                ),
            )
            await FingerprintService.refresh_asset_fingerprint(db, asset.id)
            processed += 1

        await FingerprintService.finish_collection_run(
            db,
            run.id,
            status="completed",
            success_count=processed,
            failure_count=0,
            skipped_count=skipped,
            metrics_json={"tenant": tenant, "agents_seen": len(agents), "assets_matched": processed},
        )
        return {
            "tenant": tenant,
            "agents_seen": len(agents),
            "processed": processed,
            "skipped": skipped,
        }
