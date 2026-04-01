import logging
from typing import Any, Dict, Iterable

from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.glpi_mysql import GLPIMySQLConnector
from app.models.asset import Asset, AssetInterface, AssetInterfaceIP, Monitor
from app.models.identity import Identity
from app.models.organization import Entity, Location
from app.models.software import Software
from app.models.ticket import Ticket

logger = logging.getLogger(__name__)


class GLPIService:
    @staticmethod
    async def sync_tenant(db: AsyncSession, tenant: str) -> Dict[str, Dict[str, Any]]:
        logger.info("Starting GLPI Sync for tenant=%s", tenant)
        stage_stats: Dict[str, Dict[str, Any]] = {}

        def chunker(seq: list[dict], size: int) -> Iterable[list[dict]]:
            for pos in range(0, len(seq), size):
                yield seq[pos : pos + size]

        def mark_stage(stage: str, *, read: int = 0, upserted: int = 0, skipped: int = 0, error: str | None = None):
            stage_stats[stage] = {
                "read": read,
                "upserted": upserted,
                "skipped": skipped,
                "error": error,
            }

        try:
            connector = GLPIMySQLConnector(tenant)
        except Exception as e:
            msg = f"Failed to init connector for tenant={tenant}: {e}"
            logger.error(msg)
            mark_stage("connector", error=msg)
            return stage_stats

        glpi_id_to_asset: dict[int, int] = {}

        # 1) Entities
        try:
            entities = await connector.fetch_entities()
            values = [{"glpi_id": e["id"], "name": e["name"], "tenant": tenant} for e in entities if e.get("name")]
            for chunk in chunker(values, 500):
                stmt = insert(Entity).values(chunk)
                stmt = stmt.on_conflict_do_update(
                    constraint="uq_entity_glpi_tenant",
                    set_={"name": stmt.excluded.name, "tenant": stmt.excluded.tenant},
                )
                await db.execute(stmt)
            await db.commit()
            mark_stage("org_entities", read=len(entities), upserted=len(values))
        except Exception as e:
            await db.rollback()
            logger.error("[%s] Error syncing entities: %s", tenant, e)
            mark_stage("org_entities", error=str(e))

        # 2) Locations
        try:
            locations = await connector.fetch_locations()
            values = [
                {"glpi_id": l["id"], "name": l["name"], "completename": l.get("completename"), "tenant": tenant}
                for l in locations
                if l.get("name")
            ]
            for chunk in chunker(values, 500):
                stmt = insert(Location).values(chunk)
                stmt = stmt.on_conflict_do_update(
                    constraint="uq_location_glpi_tenant",
                    set_={
                        "name": stmt.excluded.name,
                        "completename": stmt.excluded.completename,
                        "tenant": stmt.excluded.tenant,
                    },
                )
                await db.execute(stmt)
            await db.commit()
            mark_stage("org_locations", read=len(locations), upserted=len(values))
        except Exception as e:
            await db.rollback()
            logger.error("[%s] Error syncing locations: %s", tenant, e)
            mark_stage("org_locations", error=str(e))

        # 3) Identities (tenant-scoped unique key)
        try:
            users = await connector.fetch_users()
            values: list[dict[str, Any]] = []
            seen_usernames: set[str] = set()
            for u in sorted(users, key=lambda x: x.get("is_deleted", 0)):
                raw_name = (u.get("name") or "").strip().lower()
                if not raw_name or raw_name in seen_usernames:
                    continue
                seen_usernames.add(raw_name)
                values.append(
                    {
                        "glpi_id": u["id"],
                        "tenant": tenant,
                        "username": raw_name,
                        "display_name": f"{u.get('firstname') or ''} {u.get('realname') or ''}".strip() or raw_name,
                        "is_active": not bool(u.get("is_deleted", 0)),
                        "last_seen": func.now(),
                    }
                )

            for chunk in chunker(values, 500):
                stmt = insert(Identity).values(chunk)
                stmt = stmt.on_conflict_do_update(
                    constraint="uq_identity_tenant_username",
                    set_={
                        "glpi_id": stmt.excluded.glpi_id,
                        "display_name": func.coalesce(stmt.excluded.display_name, Identity.display_name),
                        "is_active": stmt.excluded.is_active,
                        "last_seen": func.now(),
                    },
                )
                await db.execute(stmt)
            await db.commit()
            mark_stage("identity_users", read=len(users), upserted=len(values))
        except Exception as e:
            await db.rollback()
            logger.error("[%s] Error syncing users: %s", tenant, e)
            mark_stage("identity_users", error=str(e))

        # 4) Assets (tenant + glpi_id key)
        try:
            computers = await connector.fetch_computers()
            db_entities = (await db.execute(select(Entity.id, Entity.glpi_id).where(Entity.tenant == tenant))).all()
            entity_map = {row.glpi_id: row.id for row in db_entities if row.glpi_id}

            db_locs = (await db.execute(select(Location.id, Location.glpi_id).where(Location.tenant == tenant))).all()
            loc_map = {row.glpi_id: row.id for row in db_locs if row.glpi_id}

            values: list[dict[str, Any]] = []
            for c in computers:
                if not c.get("id") or not c.get("name"):
                    continue
                values.append(
                    {
                        "glpi_id": c["id"],
                        "tenant": tenant,
                        "source": f"glpi_{tenant}",
                        "name": c["name"].lower().strip(),
                        "hostname": c["name"].lower().strip(),
                        "serial": c.get("serial"),
                        "entity_id": entity_map.get(c.get("entities_id")),
                        "location_id": loc_map.get(c.get("locations_id")),
                        "glpi_user": c.get("glpi_user"),
                        "contact": c.get("contact"),
                        "os_name": c.get("operating_system"),
                        "manufacturer": c.get("manufacturer"),
                        "device_type": (
                            "server"
                            if c.get("device_type_name")
                            and "server" in c.get("device_type_name", "").lower()
                            else "workstation"
                        ),
                        "storage_total": c.get("storage_total"),
                        "storage_free": c.get("storage_free"),
                        "has_antivirus": c.get("has_antivirus"),
                        "antivirus_name": c.get("antivirus_name"),
                        "antivirus_is_active": c.get("antivirus_is_active"),
                        "last_glpi_sync": func.now(),
                    }
                )

            for chunk in chunker(values, 500):
                stmt = insert(Asset).values(chunk)
                stmt = stmt.on_conflict_do_update(
                    constraint="uq_asset_tenant_glpi",
                    set_={
                        "source": stmt.excluded.source,
                        "name": stmt.excluded.name,
                        "hostname": stmt.excluded.hostname,
                        "serial": stmt.excluded.serial,
                        "entity_id": stmt.excluded.entity_id,
                        "location_id": stmt.excluded.location_id,
                        "glpi_user": stmt.excluded.glpi_user,
                        "contact": stmt.excluded.contact,
                        "os_name": func.coalesce(stmt.excluded.os_name, Asset.os_name),
                        "manufacturer": func.coalesce(stmt.excluded.manufacturer, Asset.manufacturer),
                        "device_type": func.coalesce(stmt.excluded.device_type, Asset.device_type),
                        "storage_total": stmt.excluded.storage_total,
                        "storage_free": stmt.excluded.storage_free,
                        "has_antivirus": stmt.excluded.has_antivirus,
                        "antivirus_name": stmt.excluded.antivirus_name,
                        "antivirus_is_active": stmt.excluded.antivirus_is_active,
                        "last_glpi_sync": func.now(),
                    },
                )
                await db.execute(stmt)
            await db.commit()

            assets_all = (
                await db.execute(select(Asset.id, Asset.glpi_id).where(Asset.tenant == tenant, Asset.glpi_id.is_not(None)))
            ).all()
            glpi_id_to_asset = {row.glpi_id: row.id for row in assets_all}

            mark_stage("asset_computers", read=len(computers), upserted=len(values))
        except Exception as e:
            await db.rollback()
            logger.error("[%s] Error syncing computers: %s", tenant, e)
            mark_stage("asset_computers", error=str(e))

        # 5) Network ports + IPs (idempotent via GLPI ids)
        try:
            ports = await connector.fetch_network_ports()
            if not glpi_id_to_asset:
                assets_all = (
                    await db.execute(select(Asset.id, Asset.glpi_id).where(Asset.tenant == tenant, Asset.glpi_id.is_not(None)))
                ).all()
                glpi_id_to_asset = {row.glpi_id: row.id for row in assets_all}

            # Deduplicate by GLPI keys before bulk upsert to avoid
            # "ON CONFLICT ... cannot affect row a second time".
            interface_by_glpi: dict[int, dict[str, Any]] = {}
            ip_by_glpi: dict[int, dict[str, Any]] = {}
            asset_ips_to_update: dict[int, str] = {}
            skipped = 0
            duplicate_rows = 0

            for p in ports:
                asset_id = glpi_id_to_asset.get(p.get("glpi_asset_id"))
                port_id = p.get("glpi_port_id")
                if not asset_id or not port_id:
                    skipped += 1
                    continue

                iface_candidate = {
                    "asset_id": asset_id,
                    "tenant": tenant,
                    "glpi_id": port_id,
                    "name": (p.get("port_name") or "eth0"),
                    "mac_address": (p.get("mac") or "").lower() or None,
                }
                if port_id in interface_by_glpi:
                    duplicate_rows += 1
                    # Prefer the row with filled MAC/name if available.
                    current = interface_by_glpi[port_id]
                    if (not current.get("mac_address") and iface_candidate.get("mac_address")) or (
                        current.get("name") in (None, "", "eth0") and iface_candidate.get("name")
                    ):
                        interface_by_glpi[port_id] = iface_candidate
                else:
                    interface_by_glpi[port_id] = iface_candidate

                ip = (p.get("ip_address") or "").strip()
                glpi_ip_id = p.get("glpi_ip_id")
                if ip and ip != "127.0.0.1":
                    asset_ips_to_update.setdefault(asset_id, ip)
                if ip and glpi_ip_id:
                    if glpi_ip_id in ip_by_glpi:
                        duplicate_rows += 1
                    ip_by_glpi[glpi_ip_id] = {
                        "tenant": tenant,
                        "glpi_id": glpi_ip_id,
                        "interface_id": port_id,  # temporary key, remapped below
                        "ip": ip,
                        "version": p.get("ip_version") or (6 if ":" in ip else 4),
                    }

            interface_values = list(interface_by_glpi.values())
            ip_values = list(ip_by_glpi.values())

            if interface_values:
                for chunk in chunker(interface_values, 500):
                    stmt = insert(AssetInterface).values(chunk)
                    stmt = stmt.on_conflict_do_update(
                        constraint="uq_asset_interface_tenant_glpi",
                        set_={
                            "asset_id": stmt.excluded.asset_id,
                            "name": stmt.excluded.name,
                            "mac_address": stmt.excluded.mac_address,
                        },
                    )
                    await db.execute(stmt)
                await db.flush()

            # Build map glpi_port_id -> xdr_interface_id
            interface_rows = (
                await db.execute(
                    select(AssetInterface.id, AssetInterface.glpi_id)
                    .where(AssetInterface.tenant == tenant, AssetInterface.glpi_id.is_not(None))
                )
            ).all()
            interface_id_by_glpi = {row.glpi_id: row.id for row in interface_rows if row.glpi_id}

            if ip_values:
                normalized_ip_values: list[dict[str, Any]] = []
                for ip_row in ip_values:
                    iface_id = interface_id_by_glpi.get(ip_row["interface_id"])
                    if not iface_id:
                        skipped += 1
                        continue
                    normalized_ip_values.append(
                        {
                            "tenant": tenant,
                            "glpi_id": ip_row["glpi_id"],
                            "interface_id": iface_id,
                            "ip": ip_row["ip"],
                            "version": ip_row["version"],
                        }
                    )
                for chunk in chunker(normalized_ip_values, 500):
                    stmt = insert(AssetInterfaceIP).values(chunk)
                    stmt = stmt.on_conflict_do_update(
                        constraint="uq_asset_interface_ip_tenant_glpi",
                        set_={
                            "interface_id": stmt.excluded.interface_id,
                            "ip": stmt.excluded.ip,
                            "version": stmt.excluded.version,
                        },
                    )
                    await db.execute(stmt)

            for asset_id, ip in asset_ips_to_update.items():
                await db.execute(
                    update(Asset)
                    .where(Asset.id == asset_id)
                    .where(or_(Asset.ip.is_(None), Asset.ip == ""))
                    .values(ip=ip)
                )

            await db.commit()
            mark_stage(
                "network_ports",
                read=len(ports),
                upserted=len(interface_values) + len(ip_values),
                skipped=skipped + duplicate_rows,
            )
        except Exception as e:
            await db.rollback()
            logger.error("[%s] Error syncing network ports: %s", tenant, e)
            mark_stage("network_ports", error=str(e))

        # 6) Tickets
        try:
            tickets = await connector.fetch_tickets(limit=2000)
            values = [
                {
                    "glpi_id": t["id"],
                    "tenant": tenant,
                    "title": t.get("title"),
                    "status": t.get("status"),
                    "priority": t.get("priority"),
                    "date_creation": t.get("date_creation"),
                    "date_solved": t.get("date_solved"),
                }
                for t in tickets
                if t.get("title")
            ]
            for chunk in chunker(values, 500):
                stmt = insert(Ticket).values(chunk)
                stmt = stmt.on_conflict_do_update(
                    constraint="uq_ticket_tenant_glpi",
                    set_={
                        "title": stmt.excluded.title,
                        "status": stmt.excluded.status,
                        "priority": stmt.excluded.priority,
                        "date_creation": stmt.excluded.date_creation,
                        "date_solved": stmt.excluded.date_solved,
                    },
                )
                await db.execute(stmt)
            await db.commit()
            mark_stage("ticket_tickets", read=len(tickets), upserted=len(values))
        except Exception as e:
            await db.rollback()
            logger.error("[%s] Error syncing tickets: %s", tenant, e)
            mark_stage("ticket_tickets", error=str(e))

        # 7) Monitors
        try:
            monitors_raw = await connector.fetch_monitors()
            if not glpi_id_to_asset:
                assets_all = (
                    await db.execute(select(Asset.id, Asset.glpi_id).where(Asset.tenant == tenant, Asset.glpi_id.is_not(None)))
                ).all()
                glpi_id_to_asset = {row.glpi_id: row.id for row in assets_all}

            inserted = 0
            skipped = 0
            for m in monitors_raw:
                asset_id = glpi_id_to_asset.get(m.get("glpi_asset_id"))
                if not asset_id:
                    skipped += 1
                    continue
                serial = m.get("serial") or ""
                product_code = m.get("name") or ""
                existing = (
                    await db.execute(
                        select(Monitor.id)
                        .where(Monitor.asset_id == asset_id, Monitor.serial == serial, Monitor.product_code == product_code)
                        .limit(1)
                    )
                ).first()
                if existing:
                    skipped += 1
                    continue
                db.add(
                    Monitor(
                        asset_id=asset_id,
                        serial=serial,
                        manufacturer=m.get("manufacturer") or "",
                        product_code=product_code,
                    )
                )
                inserted += 1

            if inserted:
                await db.commit()
            mark_stage("asset_monitors", read=len(monitors_raw), upserted=inserted, skipped=skipped)
        except Exception as e:
            await db.rollback()
            logger.error("[%s] Error syncing monitors: %s", tenant, e)
            mark_stage("asset_monitors", error=str(e))

        # 8) Softwares
        try:
            softwares_raw = await connector.fetch_softwares()
            if not glpi_id_to_asset:
                assets_all = (
                    await db.execute(select(Asset.id, Asset.glpi_id).where(Asset.tenant == tenant, Asset.glpi_id.is_not(None)))
                ).all()
                glpi_id_to_asset = {row.glpi_id: row.id for row in assets_all}

            sw_by_asset: dict[int, list[dict[str, Any]]] = {}
            for sw in softwares_raw:
                asset_id = glpi_id_to_asset.get(sw.get("glpi_asset_id"))
                if asset_id:
                    sw_by_asset.setdefault(asset_id, []).append(sw)

            inserted = 0
            skipped = 0
            for asset_id, sw_list in sw_by_asset.items():
                existing_names = set()
                existing_sw = (await db.execute(select(Software.name, Software.version).where(Software.asset_id == asset_id))).all()
                for name, version in existing_sw:
                    existing_names.add((name, version or ""))

                for sw in sw_list:
                    key = ((sw.get("software_name") or "").strip(), (sw.get("version") or "").strip())
                    if not key[0] or key in existing_names:
                        skipped += 1
                        continue
                    db.add(
                        Software(
                            asset_id=asset_id,
                            name=key[0],
                            version=key[1],
                            publisher=sw.get("publisher") or "",
                            glpi_software_id=sw.get("software_id"),
                        )
                    )
                    existing_names.add(key)
                    inserted += 1

            if inserted:
                await db.commit()
            mark_stage("asset_software", read=len(softwares_raw), upserted=inserted, skipped=skipped)
        except Exception as e:
            await db.rollback()
            logger.error("[%s] Error syncing softwares: %s", tenant, e)
            mark_stage("asset_software", error=str(e))

        # 9) Auto-correlation (glpi_user + contact)
        try:
            from app.services.correlation_service import CorrelationService

            created = await CorrelationService.run_exact_match(db)
            mark_stage("correlation_auto", read=0, upserted=created)
            logger.info("[%s] Auto-correlation created %s new matches", tenant, created)
        except Exception as e:
            logger.error("[%s] Error in auto-correlation: %s", tenant, e)
            mark_stage("correlation_auto", error=str(e))

        logger.info("Finished GLPI Sync tenant=%s stats=%s", tenant, stage_stats)
        return stage_stats
