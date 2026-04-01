from __future__ import annotations

import asyncio
import re
import subprocess
from datetime import timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.asset import Asset
from app.models.fingerprint import AssetCollectionState, AssetNetworkInterface
from app.models.observation import AssetInventoryNetwork, NetworkAttachment
from app.services.collection_credentials_service import CollectionCredentialsService
from app.services.fingerprint_service import FingerprintService, ProtocolStateUpdate, normalize_mac, normalize_text, utcnow


class SNMPEnrichmentService:
    @staticmethod
    async def collect_asset(db: AsyncSession, asset_id: int) -> dict[str, Any]:
        asset = (await db.execute(select(Asset).where(Asset.id == asset_id))).scalar_one_or_none()
        if asset is None:
            return {"status": "missing"}

        state = (
            await db.execute(
                select(AssetCollectionState).where(
                    AssetCollectionState.asset_id == asset.id,
                    AssetCollectionState.protocol == "snmp",
                )
            )
        ).scalar_one_or_none()
        previous_failures = int(state.failure_count or 0) if state else 0

        if not asset.ip:
            await FingerprintService.record_collection_state(
                db,
                ProtocolStateUpdate(
                    asset_id=asset.id,
                    protocol="snmp",
                    eligibility_status="ineligible",
                    poll_interval_seconds=21600,
                    last_attempt_at=utcnow(),
                    last_failure_at=utcnow(),
                    failure_count=previous_failures + 1,
                    next_retry_at=utcnow(),
                    last_error="asset_missing_ip",
                ),
            )
            return {"status": "ineligible", "reason": "asset_missing_ip"}

        credential = await CollectionCredentialsService.resolve_for_asset(db, asset=asset, protocol="snmp")
        if credential is None:
            retry_at = utcnow() + SNMPEnrichmentService._retry_delay(previous_failures + 1)
            await FingerprintService.record_collection_state(
                db,
                ProtocolStateUpdate(
                    asset_id=asset.id,
                    protocol="snmp",
                    eligibility_status="partial",
                    poll_interval_seconds=21600,
                    last_attempt_at=utcnow(),
                    last_failure_at=utcnow(),
                    failure_count=previous_failures + 1,
                    next_retry_at=retry_at,
                    last_error="credential_onboarding_required",
                ),
            )
            return {"status": "partial", "reason": "credential_onboarding_required"}

        run = await FingerprintService.create_collection_run(
            db,
            job_type="snmp_enrichment",
            scope=asset.ip,
            asset_count=1,
            metrics_json={"asset_id": asset.id, "ip": asset.ip},
        )
        try:
            bundle = CollectionCredentialsService.expose_secret_bundle(credential)
            payload = await SNMPEnrichmentService._collect_snmp(asset.ip, bundle)
            if not SNMPEnrichmentService._payload_has_signal(payload):
                raise RuntimeError("snmp_no_signal_collected")
            await SNMPEnrichmentService._persist_payload(db, asset, payload)
            await FingerprintService.record_collection_state(
                db,
                ProtocolStateUpdate(
                    asset_id=asset.id,
                    protocol="snmp",
                    eligibility_status="success",
                    poll_interval_seconds=900 if asset.device_type in {"switch", "router", "server"} else 21600,
                    credential_profile_id=credential.id,
                    last_attempt_at=utcnow(),
                    last_success_at=utcnow(),
                    failure_count=0,
                    next_retry_at=utcnow(),
                    last_confidence=85.0,
                    extra_state_json={"credential_id": credential.id, "collector": payload.get("collector")},
                ),
                commit=False,
            )
            await FingerprintService.refresh_asset_fingerprint(db, asset.id)
            await FingerprintService.finish_collection_run(
                db,
                run.id,
                status="completed",
                success_count=1,
                failure_count=0,
                skipped_count=0,
                metrics_json={
                    "asset_id": asset.id,
                    "ip": asset.ip,
                    "collector": payload.get("collector"),
                    "interfaces": len(payload.get("interfaces") or []),
                    "attachments": len(payload.get("attachments") or []),
                    "mac_table_entries": int(payload.get("mac_table_entries") or 0),
                },
            )
            return {
                "status": "success",
                "asset_id": asset.id,
                "collector": payload.get("collector"),
                "interface_count": len(payload.get("interfaces") or []),
            }
        except asyncio.TimeoutError:
            error_message = "snmp_collection_timeout"
            retry_at = utcnow() + SNMPEnrichmentService._retry_delay(previous_failures + 1)
            await FingerprintService.record_collection_state(
                db,
                ProtocolStateUpdate(
                    asset_id=asset.id,
                    protocol="snmp",
                    eligibility_status="partial",
                    poll_interval_seconds=21600,
                    credential_profile_id=credential.id,
                    last_attempt_at=utcnow(),
                    last_failure_at=utcnow(),
                    failure_count=previous_failures + 1,
                    next_retry_at=retry_at,
                    last_error=error_message,
                ),
                commit=False,
            )
            await FingerprintService.finish_collection_run(
                db,
                run.id,
                status="failed",
                success_count=0,
                failure_count=1,
                skipped_count=0,
                metrics_json={"asset_id": asset.id, "ip": asset.ip, "error": error_message},
            )
            return {"status": "error", "asset_id": asset.id, "error": error_message}
        except Exception as exc:
            error_message = SNMPEnrichmentService._normalize_error(exc)
            retry_at = utcnow() + SNMPEnrichmentService._retry_delay(previous_failures + 1)
            await FingerprintService.record_collection_state(
                db,
                ProtocolStateUpdate(
                    asset_id=asset.id,
                    protocol="snmp",
                    eligibility_status="partial",
                    poll_interval_seconds=21600,
                    credential_profile_id=credential.id,
                    last_attempt_at=utcnow(),
                    last_failure_at=utcnow(),
                    failure_count=previous_failures + 1,
                    next_retry_at=retry_at,
                    last_error=error_message[:500],
                ),
                commit=False,
            )
            await FingerprintService.finish_collection_run(
                db,
                run.id,
                status="failed",
                success_count=0,
                failure_count=1,
                skipped_count=0,
                metrics_json={"asset_id": asset.id, "ip": asset.ip, "error": error_message[:500]},
            )
            return {"status": "error", "asset_id": asset.id, "error": error_message}

    @staticmethod
    async def _collect_snmp(ip_address: str, credential: dict[str, Any]) -> dict[str, Any]:
        settings = CollectionCredentialsService.normalize_settings(credential.get("settings_json"))
        timeout_seconds = max(5, int(settings.get("overall_timeout_seconds", 20)))
        return await asyncio.wait_for(
            asyncio.to_thread(SNMPEnrichmentService._collect_snmp_sync, ip_address, credential),
            timeout=timeout_seconds,
        )

    @staticmethod
    def _collect_snmp_sync(ip_address: str, credential: dict[str, Any]) -> dict[str, Any]:
        try:
            return SNMPEnrichmentService._collect_snmp_easysnmp(ip_address, credential)
        except RuntimeError as exc:
            if str(exc) != "easysnmp_not_installed":
                raise
        return SNMPEnrichmentService._collect_snmp_cli(ip_address, credential)

    @staticmethod
    def _collect_snmp_easysnmp(ip_address: str, credential: dict[str, Any]) -> dict[str, Any]:
        try:
            from easysnmp import Session  # type: ignore
        except ImportError as exc:
            raise RuntimeError("easysnmp_not_installed") from exc

        settings = CollectionCredentialsService.normalize_settings(credential.get("settings_json"))
        version = str(settings.get("snmp_version", "2c")).lower()
        if version == "3":
            session = Session(
                hostname=ip_address,
                version=3,
                security_username=credential.get("username"),
                auth_protocol=settings.get("auth_protocol", "MD5"),
                auth_password=credential.get("secret"),
                privacy_protocol=settings.get("privacy_protocol", "DES"),
                privacy_password=credential.get("secondary_secret"),
                security_level=settings.get("security_level", "auth_with_privacy"),
                timeout=int(settings.get("timeout", 2)),
                retries=int(settings.get("retries", 1)),
            )
        else:
            session = Session(
                hostname=ip_address,
                version=2,
                community=credential.get("secret"),
                timeout=int(settings.get("timeout", 2)),
                retries=int(settings.get("retries", 1)),
            )

        sysname = SNMPEnrichmentService._safe_get(session, ".1.3.6.1.2.1.1.5.0")
        sysdescr = SNMPEnrichmentService._safe_get(session, ".1.3.6.1.2.1.1.1.0")
        sysobjectid = SNMPEnrichmentService._safe_get(session, ".1.3.6.1.2.1.1.2.0")
        syslocation = SNMPEnrichmentService._safe_get(session, ".1.3.6.1.2.1.1.6.0")
        uptime = SNMPEnrichmentService._safe_get(session, ".1.3.6.1.2.1.1.3.0")
        serial = SNMPEnrichmentService._first_non_empty(
            SNMPEnrichmentService._safe_get(session, ".1.3.6.1.2.1.47.1.1.1.1.11.1"),
            SNMPEnrichmentService._safe_get(session, ".1.3.6.1.4.1.9.3.6.3.0"),
        )
        firmware = SNMPEnrichmentService._safe_get(session, ".1.3.6.1.2.1.47.1.1.1.1.10.1")
        ent_model = SNMPEnrichmentService._safe_get(session, ".1.3.6.1.2.1.47.1.1.1.1.13.1")

        if_names = SNMPEnrichmentService._safe_walk(session, ".1.3.6.1.2.1.31.1.1.1.1")
        if_descr = SNMPEnrichmentService._safe_walk(session, ".1.3.6.1.2.1.2.2.1.2")
        if_alias = SNMPEnrichmentService._safe_walk(session, ".1.3.6.1.2.1.31.1.1.1.18")
        if_macs = SNMPEnrichmentService._safe_walk(session, ".1.3.6.1.2.1.2.2.1.6")
        if_admin = SNMPEnrichmentService._safe_walk(session, ".1.3.6.1.2.1.2.2.1.7")
        if_oper = SNMPEnrichmentService._safe_walk(session, ".1.3.6.1.2.1.2.2.1.8")
        if_speed = SNMPEnrichmentService._safe_walk(session, ".1.3.6.1.2.1.2.2.1.5")
        if_mtu = SNMPEnrichmentService._safe_walk(session, ".1.3.6.1.2.1.2.2.1.4")
        if_vlan = SNMPEnrichmentService._safe_walk(session, ".1.3.6.1.2.1.17.7.1.4.5.1.1")
        bridge_table = SNMPEnrichmentService._safe_walk(session, ".1.3.6.1.2.1.17.4.3.1.1")

        names = SNMPEnrichmentService._walk_to_map(if_names) or SNMPEnrichmentService._walk_to_map(if_descr)
        descriptions = SNMPEnrichmentService._walk_to_map(if_alias) or SNMPEnrichmentService._walk_to_map(if_descr)
        macs = {key: normalize_mac(value) for key, value in SNMPEnrichmentService._walk_to_map(if_macs).items()}
        admin = SNMPEnrichmentService._walk_to_map(if_admin)
        oper = SNMPEnrichmentService._walk_to_map(if_oper)
        speed = SNMPEnrichmentService._walk_to_map(if_speed)
        mtu = SNMPEnrichmentService._walk_to_map(if_mtu)
        vlan = SNMPEnrichmentService._walk_to_map(if_vlan)

        interfaces = []
        attachments = []
        for if_index, name in names.items():
            normalized_name = normalize_text(name) or f"if-{if_index}"
            interface = {
                "if_index": SNMPEnrichmentService._to_int(if_index),
                "name": normalized_name,
                "description": normalize_text(descriptions.get(if_index)) or normalized_name,
                "admin_status": SNMPEnrichmentService._status_label(admin.get(if_index)),
                "oper_status": SNMPEnrichmentService._status_label(oper.get(if_index)),
                "speed_bps": SNMPEnrichmentService._to_int(speed.get(if_index)),
                "mac_address": normalize_mac(macs.get(if_index)),
                "mtu": SNMPEnrichmentService._to_int(mtu.get(if_index)),
                "duplex": None,
                "ip_addresses_json": [],
                "vlan": SNMPEnrichmentService._to_int(vlan.get(if_index)),
            }
            interfaces.append(interface)
            if interface["vlan"] or interface["oper_status"] == "up":
                attachments.append(
                    {
                        "switch_name": normalize_text(sysname) or ip_address,
                        "switch_port": normalized_name,
                        "vlan": interface["vlan"],
                        "ssid": None,
                        "ap_name": None,
                        "controller_name": None,
                        "ip": ip_address,
                        "mac_address": interface["mac_address"],
                        "confidence_score": 85,
                    }
                )

        model = SNMPEnrichmentService._first_non_empty(ent_model, SNMPEnrichmentService._model_from_descr(sysdescr))
        manufacturer = SNMPEnrichmentService._first_non_empty(
            SNMPEnrichmentService._manufacturer_from_descr(sysdescr),
            SNMPEnrichmentService._manufacturer_from_object_id(sysobjectid),
        )

        return {
            "collector": "easysnmp",
            "sysname": normalize_text(sysname),
            "sysdescr": normalize_text(sysdescr),
            "sysobjectid": normalize_text(sysobjectid),
            "syslocation": normalize_text(syslocation),
            "uptime": normalize_text(uptime),
            "manufacturer": manufacturer,
            "model": model,
            "serial": normalize_text(serial),
            "firmware": normalize_text(firmware),
            "interfaces": interfaces,
            "attachments": attachments,
            "mac_table_entries": len(bridge_table),
            "raw": {
                "sysName": sysname,
                "sysDescr": sysdescr,
                "sysObjectID": sysobjectid,
                "sysLocation": syslocation,
                "sysUpTime": uptime,
            },
        }

    @staticmethod
    def _collect_snmp_cli(ip_address: str, credential: dict[str, Any]) -> dict[str, Any]:
        settings = CollectionCredentialsService.normalize_settings(credential.get("settings_json"))
        version = str(settings.get("snmp_version", "2c")).lower()

        def snmp_get(oid: str) -> str | None:
            command = ["snmpget", *SNMPEnrichmentService._cli_auth_args(credential, version), "-Oqv", ip_address, oid]
            return SNMPEnrichmentService._run_snmp_command(command)

        def snmp_walk(oid: str) -> dict[str, str]:
            command = ["snmpwalk", *SNMPEnrichmentService._cli_auth_args(credential, version), "-On", ip_address, oid]
            output = SNMPEnrichmentService._run_snmp_command(command)
            return SNMPEnrichmentService._parse_cli_walk(output or "")

        sysname = snmp_get(".1.3.6.1.2.1.1.5.0")
        sysdescr = snmp_get(".1.3.6.1.2.1.1.1.0")
        sysobjectid = snmp_get(".1.3.6.1.2.1.1.2.0")
        syslocation = snmp_get(".1.3.6.1.2.1.1.6.0")
        uptime = snmp_get(".1.3.6.1.2.1.1.3.0")
        if_descr = snmp_walk(".1.3.6.1.2.1.2.2.1.2")
        if_macs = snmp_walk(".1.3.6.1.2.1.2.2.1.6")
        if_admin = snmp_walk(".1.3.6.1.2.1.2.2.1.7")
        if_oper = snmp_walk(".1.3.6.1.2.1.2.2.1.8")
        if_speed = snmp_walk(".1.3.6.1.2.1.2.2.1.5")

        interfaces = []
        for if_index, name in if_descr.items():
            interfaces.append(
                {
                    "if_index": SNMPEnrichmentService._to_int(if_index),
                    "name": normalize_text(name) or f"if-{if_index}",
                    "description": normalize_text(name) or f"if-{if_index}",
                    "admin_status": SNMPEnrichmentService._status_label(if_admin.get(if_index)),
                    "oper_status": SNMPEnrichmentService._status_label(if_oper.get(if_index)),
                    "speed_bps": SNMPEnrichmentService._to_int(if_speed.get(if_index)),
                    "mac_address": normalize_mac(if_macs.get(if_index)),
                    "mtu": 0,
                    "duplex": None,
                    "ip_addresses_json": [],
                    "vlan": None,
                }
            )

        return {
            "collector": "snmp-cli",
            "sysname": normalize_text(sysname),
            "sysdescr": normalize_text(sysdescr),
            "sysobjectid": normalize_text(sysobjectid),
            "syslocation": normalize_text(syslocation),
            "uptime": normalize_text(uptime),
            "manufacturer": SNMPEnrichmentService._manufacturer_from_descr(sysdescr),
            "model": SNMPEnrichmentService._model_from_descr(sysdescr),
            "serial": None,
            "firmware": None,
            "interfaces": interfaces,
            "attachments": [],
            "mac_table_entries": 0,
            "raw": {
                "sysName": sysname,
                "sysDescr": sysdescr,
                "sysObjectID": sysobjectid,
                "sysLocation": syslocation,
                "sysUpTime": uptime,
            },
        }

    @staticmethod
    async def _persist_payload(db: AsyncSession, asset: Asset, payload: dict[str, Any]) -> None:
        stmt = insert(AssetInventoryNetwork).values(
            asset_id=asset.id,
            source_system="snmp",
            environment="prod",
            tenant=asset.tenant,
            site=None,
            segment=asset.subnet,
            sysname=payload.get("sysname"),
            sysdescr=payload.get("sysdescr"),
            sysobjectid=payload.get("sysobjectid"),
            syslocation=payload.get("syslocation"),
            serial=payload.get("serial"),
            manufacturer=payload.get("manufacturer"),
            model=payload.get("model"),
            interface_count=len(payload.get("interfaces") or []),
            mac_table_entries=int(payload.get("mac_table_entries") or 0),
            last_snmp_poll_at=utcnow(),
            raw_ref=payload.get("raw") or {},
        )
        stmt = stmt.on_conflict_do_update(
            constraint="uq_asset_inventory_network_asset_source",
            set_={
                "sysname": stmt.excluded.sysname,
                "sysdescr": stmt.excluded.sysdescr,
                "sysobjectid": stmt.excluded.sysobjectid,
                "syslocation": stmt.excluded.syslocation,
                "serial": stmt.excluded.serial,
                "manufacturer": stmt.excluded.manufacturer,
                "model": stmt.excluded.model,
                "interface_count": stmt.excluded.interface_count,
                "mac_table_entries": stmt.excluded.mac_table_entries,
                "last_snmp_poll_at": stmt.excluded.last_snmp_poll_at,
                "raw_ref": stmt.excluded.raw_ref,
            },
        )
        await db.execute(stmt)

        await db.execute(
            delete(AssetNetworkInterface).where(
                AssetNetworkInterface.asset_id == asset.id,
                AssetNetworkInterface.source_system == "snmp",
            )
        )
        await db.execute(
            delete(NetworkAttachment).where(
                NetworkAttachment.asset_id == asset.id,
                NetworkAttachment.source_system == "snmp",
            )
        )

        for interface in payload.get("interfaces") or []:
            iface_stmt = insert(AssetNetworkInterface).values(
                asset_id=asset.id,
                source_system="snmp",
                if_index=int(interface.get("if_index") or 0),
                name=interface.get("name"),
                description=interface.get("description"),
                admin_status=interface.get("admin_status"),
                oper_status=interface.get("oper_status"),
                speed_bps=int(interface.get("speed_bps") or 0),
                mac_address=interface.get("mac_address"),
                mtu=int(interface.get("mtu") or 0),
                duplex=interface.get("duplex"),
                ip_addresses_json=interface.get("ip_addresses_json") or [],
                vlan=interface.get("vlan"),
                raw_ref=interface,
                last_seen=utcnow(),
            )
            iface_stmt = iface_stmt.on_conflict_do_update(
                constraint="uq_asset_network_interface_asset_source_ifindex",
                set_={
                    "name": iface_stmt.excluded.name,
                    "description": iface_stmt.excluded.description,
                    "admin_status": iface_stmt.excluded.admin_status,
                    "oper_status": iface_stmt.excluded.oper_status,
                    "speed_bps": iface_stmt.excluded.speed_bps,
                    "mac_address": iface_stmt.excluded.mac_address,
                    "mtu": iface_stmt.excluded.mtu,
                    "duplex": iface_stmt.excluded.duplex,
                    "ip_addresses_json": iface_stmt.excluded.ip_addresses_json,
                    "vlan": iface_stmt.excluded.vlan,
                    "raw_ref": iface_stmt.excluded.raw_ref,
                    "last_seen": iface_stmt.excluded.last_seen,
                },
            )
            await db.execute(iface_stmt)
            await FingerprintService.upsert_attribute_fact(
                db,
                asset_id=asset.id,
                namespace="snmp.interface",
                attribute_key=f"ifIndex.{interface.get('if_index')}",
                attribute_value=interface,
                normalized_value=normalize_text(interface.get("name")),
                source_system="snmp",
                source_type="network",
                source_record_uid=f"{asset.id}:{interface.get('if_index')}",
                confidence_score=85,
                collected_at=utcnow(),
            )
            await FingerprintService.upsert_identifier(
                db,
                asset_id=asset.id,
                identifier_type="mac",
                identifier_value_normalized=normalize_mac(interface.get("mac_address")),
                source_type="network",
                source_system="snmp",
                confidence_score=85,
            )

        for attachment in payload.get("attachments") or []:
            db.add(
                NetworkAttachment(
                    asset_id=asset.id,
                    source_system="snmp",
                    switch_name=attachment.get("switch_name"),
                    switch_port=attachment.get("switch_port"),
                    vlan=attachment.get("vlan"),
                    ssid=attachment.get("ssid"),
                    ap_name=attachment.get("ap_name"),
                    controller_name=attachment.get("controller_name"),
                    ip=attachment.get("ip"),
                    mac_address=attachment.get("mac_address"),
                    confidence_score=attachment.get("confidence_score") or 85,
                    last_seen=utcnow(),
                    metadata_json=attachment,
                )
            )

        for key in ("sysname", "sysdescr", "sysobjectid", "syslocation", "manufacturer", "model", "serial", "firmware"):
            await FingerprintService.upsert_attribute_fact(
                db,
                asset_id=asset.id,
                namespace="snmp.system",
                attribute_key=key,
                attribute_value=payload.get(key),
                normalized_value=normalize_text(payload.get(key)),
                source_system="snmp",
                source_type="network",
                source_record_uid=asset.ip,
                confidence_score=85,
                collected_at=utcnow(),
            )
        await db.commit()

    @staticmethod
    def _run_snmp_command(command: list[str]) -> str | None:
        process = subprocess.run(command, capture_output=True, text=True, check=False)
        if process.returncode != 0:
            raise RuntimeError((process.stderr or "").strip() or "snmp_command_failed")
        return (process.stdout or "").strip()

    @staticmethod
    def _payload_has_signal(payload: dict[str, Any]) -> bool:
        return any(
            (
                normalize_text(payload.get("sysname")),
                normalize_text(payload.get("sysdescr")),
                normalize_text(payload.get("sysobjectid")),
                normalize_text(payload.get("manufacturer")),
                normalize_text(payload.get("model")),
                normalize_text(payload.get("serial")),
                normalize_text(payload.get("firmware")),
                payload.get("interfaces"),
                payload.get("attachments"),
                int(payload.get("mac_table_entries") or 0) > 0,
            )
        )

    @staticmethod
    def _normalize_error(exc: Exception) -> str:
        message = (str(exc) or exc.__class__.__name__).strip() or exc.__class__.__name__
        lowered = message.lower()
        if "timed out" in lowered or "timeout" in lowered:
            return "snmp_collection_timeout"
        if "no signal" in lowered:
            return "snmp_no_signal_collected"
        if "unknown user name" in lowered or "authorizationerror" in lowered:
            return "snmp_authorization_failed"
        return message[:500]

    @staticmethod
    def _cli_auth_args(credential: dict[str, Any], version: str) -> list[str]:
        settings = CollectionCredentialsService.normalize_settings(credential.get("settings_json"))
        timeout = str(int(settings.get("timeout", 2)))
        retries = str(int(settings.get("retries", 1)))
        if version == "3":
            command = [
                "-v3",
                "-l",
                str(settings.get("security_level", "authPriv")).replace("auth_with_privacy", "authPriv").replace("auth_no_privacy", "authNoPriv"),
                "-u",
                str(credential.get("username") or ""),
                "-a",
                str(settings.get("auth_protocol", "MD5")),
                "-A",
                str(credential.get("secret") or ""),
            ]
            if credential.get("secondary_secret"):
                command.extend(
                    [
                        "-x",
                        str(settings.get("privacy_protocol", "DES")),
                        "-X",
                        str(credential.get("secondary_secret") or ""),
                    ]
                )
        else:
            command = ["-v2c", "-c", str(credential.get("secret") or "public")]
        command.extend(["-t", timeout, "-r", retries])
        return command

    @staticmethod
    def _parse_cli_walk(output: str) -> dict[str, str]:
        results: dict[str, str] = {}
        for line in output.splitlines():
            match = re.match(r"^\.?(?P<oid>[\d\.]+)\.(?P<index>\d+)\s*=\s*(?P<value>.+)$", line.strip())
            if not match:
                continue
            results[match.group("index")] = SNMPEnrichmentService._strip_snmp_value(match.group("value"))
        return results

    @staticmethod
    def _strip_snmp_value(value: str | None) -> str | None:
        text = normalize_text(value)
        if not text:
            return None
        if ":" in text:
            text = text.split(":", 1)[1].strip()
        text = text.strip('"')
        return text or None

    @staticmethod
    def _safe_get(session: Any, oid: str) -> str | None:
        try:
            item = session.get(oid)
            return normalize_text(getattr(item, "value", None))
        except Exception:
            return None

    @staticmethod
    def _safe_walk(session: Any, oid: str) -> list[Any]:
        try:
            return list(session.walk(oid))
        except Exception:
            return []

    @staticmethod
    def _walk_to_map(items: list[Any]) -> dict[str, str]:
        mapped: dict[str, str] = {}
        for item in items:
            key = normalize_text(getattr(item, "oid_index", None))
            value = normalize_text(getattr(item, "value", None))
            if key and value is not None:
                mapped[key] = value
        return mapped

    @staticmethod
    def _retry_delay(failure_count: int) -> timedelta:
        if failure_count <= 1:
            return timedelta(minutes=5)
        if failure_count == 2:
            return timedelta(minutes=15)
        if failure_count == 3:
            return timedelta(hours=1)
        if failure_count == 4:
            return timedelta(hours=6)
        return timedelta(hours=24)

    @staticmethod
    def _status_label(value: str | None) -> str | None:
        mapping = {
            "1": "up",
            "2": "down",
            "3": "testing",
            "4": "unknown",
            "5": "dormant",
            "6": "notPresent",
            "7": "lowerLayerDown",
        }
        normalized = normalize_text(value)
        return mapping.get(normalized or "", normalized)

    @staticmethod
    def _to_int(value: Any) -> int:
        try:
            return int(str(value).strip())
        except Exception:
            return 0

    @staticmethod
    def _first_non_empty(*values: Any) -> str | None:
        for value in values:
            text = normalize_text(value)
            if text:
                return text
        return None

    @staticmethod
    def _manufacturer_from_descr(sysdescr: str | None) -> str | None:
        text = (sysdescr or "").lower()
        vendor_map = {
            "cisco": "Cisco",
            "aruba": "Aruba",
            "hewlett packard enterprise": "HPE",
            "hp": "HP",
            "dell": "Dell",
            "brother": "Brother",
            "epson": "Epson",
            "xerox": "Xerox",
            "ubiquiti": "Ubiquiti",
            "mikrotik": "MikroTik",
            "juniper": "Juniper",
            "samsung": "Samsung",
            "lg": "LG",
        }
        for token, label in vendor_map.items():
            if token in text:
                return label
        return None

    @staticmethod
    def _manufacturer_from_object_id(sysobjectid: str | None) -> str | None:
        oid = normalize_text(sysobjectid) or ""
        if oid.startswith("1.3.6.1.4.1.9."):
            return "Cisco"
        if oid.startswith("1.3.6.1.4.1.11."):
            return "HP"
        if oid.startswith("1.3.6.1.4.1.2636."):
            return "Juniper"
        if oid.startswith("1.3.6.1.4.1.14988."):
            return "MikroTik"
        return None

    @staticmethod
    def _model_from_descr(sysdescr: str | None) -> str | None:
        text = normalize_text(sysdescr)
        if not text:
            return None
        text = re.sub(r"\s+", " ", text)
        return text[:255]
