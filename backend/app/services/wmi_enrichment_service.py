from __future__ import annotations

import asyncio
import re
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.asset import Asset
from app.models.fingerprint import AssetCollectionState
from app.models.observation import AssetInventoryEndpoint
from app.models.software import Software
from app.services.collection_credentials_service import CollectionCredentialsService
from app.services.fingerprint_service import FingerprintService, ProtocolStateUpdate, normalize_hostname, normalize_text, utcnow


class WMIEnrichmentService:
    @staticmethod
    async def collect_asset(db: AsyncSession, asset_id: int) -> dict[str, Any]:
        asset = (await db.execute(select(Asset).where(Asset.id == asset_id))).scalar_one_or_none()
        if asset is None:
            return {"status": "missing"}

        state = (
            await db.execute(
                select(AssetCollectionState).where(
                    AssetCollectionState.asset_id == asset.id,
                    AssetCollectionState.protocol == "wmi",
                )
            )
        ).scalar_one_or_none()
        previous_failures = int(state.failure_count or 0) if state else 0

        if not FingerprintService.asset_is_windows_candidate(asset):
            await FingerprintService.record_collection_state(
                db,
                ProtocolStateUpdate(
                    asset_id=asset.id,
                    protocol="wmi",
                    eligibility_status="ineligible",
                    poll_interval_seconds=21600,
                    last_attempt_at=utcnow(),
                    last_failure_at=utcnow(),
                    failure_count=previous_failures + 1,
                    next_retry_at=utcnow(),
                    last_error="asset_not_windows_candidate",
                ),
            )
            return {"status": "ineligible", "reason": "asset_not_windows_candidate"}
        if not asset.ip:
            await FingerprintService.record_collection_state(
                db,
                ProtocolStateUpdate(
                    asset_id=asset.id,
                    protocol="wmi",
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

        credential = await CollectionCredentialsService.resolve_for_asset(db, asset=asset, protocol="wmi")
        if credential is None:
            retry_at = utcnow() + WMIEnrichmentService._retry_delay(previous_failures + 1)
            await FingerprintService.record_collection_state(
                db,
                ProtocolStateUpdate(
                    asset_id=asset.id,
                    protocol="wmi",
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
            job_type="wmi_enrichment",
            scope=asset.ip,
            asset_count=1,
            metrics_json={"asset_id": asset.id, "ip": asset.ip},
        )
        try:
            bundle = CollectionCredentialsService.expose_secret_bundle(credential)
            payload = await WMIEnrichmentService._collect_wmi(asset.ip, bundle)
            await WMIEnrichmentService._persist_payload(db, asset, payload)
            await FingerprintService.record_collection_state(
                db,
                ProtocolStateUpdate(
                    asset_id=asset.id,
                    protocol="wmi",
                    eligibility_status="success",
                    poll_interval_seconds=1800 if asset.device_type == "server" else 21600,
                    credential_profile_id=credential.id,
                    last_attempt_at=utcnow(),
                    last_success_at=utcnow(),
                    failure_count=0,
                    next_retry_at=utcnow(),
                    last_confidence=95.0,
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
                    "software_count": len(payload.get("software") or []),
                    "hotfix_count": len(payload.get("hotfixes") or []),
                    "service_count": len(payload.get("services") or []),
                    "nic_count": len(payload.get("network_interfaces") or []),
                },
            )
            return {"status": "success", "asset_id": asset.id, "software_count": len(payload.get("software") or [])}
        except Exception as exc:
            error_message = (str(exc) or exc.__class__.__name__).strip() or exc.__class__.__name__
            retry_at = utcnow() + WMIEnrichmentService._retry_delay(previous_failures + 1)
            await FingerprintService.record_collection_state(
                db,
                ProtocolStateUpdate(
                    asset_id=asset.id,
                    protocol="wmi",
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
    async def _collect_wmi(ip_address: str, credential: dict[str, Any]) -> dict[str, Any]:
        try:
            import impacket  # noqa: F401
        except ImportError as exc:
            raise RuntimeError("impacket_not_installed") from exc
        return await asyncio.to_thread(WMIEnrichmentService._collect_wmi_sync, ip_address, credential)

    @staticmethod
    def _collect_wmi_sync(ip_address: str, credential: dict[str, Any]) -> dict[str, Any]:
        from impacket.dcerpc.v5.dcom import wmi  # type: ignore
        from impacket.dcerpc.v5.dcomrt import DCOMConnection  # type: ignore
        from impacket.dcerpc.v5.dtypes import NULL  # type: ignore

        settings = CollectionCredentialsService.normalize_settings(credential.get("settings_json"))
        password = credential.get("secret") or ""
        lmhash = settings.get("lmhash") or ""
        nthash = settings.get("nthash") or ""
        namespace = str(settings.get("namespace") or "//./root/cimv2")
        kerberos = bool(settings.get("kerberos", False))
        kdc_host = settings.get("kdc_host")

        last_error: Exception | None = None
        for username, domain in WMIEnrichmentService._credential_candidates(credential, settings):
            dcom = DCOMConnection(
                ip_address,
                username,
                password,
                domain,
                lmhash,
                nthash,
                oxidResolver=True,
                doKerberos=kerberos,
                kdcHost=kdc_host,
            )
            try:
                interface = dcom.CoCreateInstanceEx(wmi.CLSID_WbemLevel1Login, wmi.IID_IWbemLevel1Login)
                login = wmi.IWbemLevel1Login(interface)
                services = login.NTLMLogin(namespace, NULL, NULL)
                login.RemRelease()

                os_rows = WMIEnrichmentService._query_rows(
                    services,
                    "SELECT Caption, Version, BuildNumber, LastBootUpTime, CSName FROM Win32_OperatingSystem",
                )
                system_rows = WMIEnrichmentService._query_rows(
                    services,
                    "SELECT Manufacturer, Model, TotalPhysicalMemory, Domain, UserName FROM Win32_ComputerSystem",
                )
                bios_rows = WMIEnrichmentService._query_rows(
                    services,
                    "SELECT SerialNumber FROM Win32_BIOS",
                )
                cpu_rows = WMIEnrichmentService._query_rows(
                    services,
                    "SELECT Name FROM Win32_Processor",
                )
                disk_rows = WMIEnrichmentService._query_rows(
                    services,
                    "SELECT DeviceID, Size, FreeSpace FROM Win32_LogicalDisk WHERE DriveType=3",
                )
                nic_rows = WMIEnrichmentService._query_rows(
                    services,
                    "SELECT Description, MACAddress, IPAddress, DNSHostName FROM Win32_NetworkAdapterConfiguration WHERE IPEnabled=True",
                )
                service_rows = WMIEnrichmentService._query_rows(
                    services,
                    "SELECT Name, State, StartMode FROM Win32_Service",
                )
                hotfix_rows = WMIEnrichmentService._query_rows(
                    services,
                    "SELECT HotFixID, InstalledOn FROM Win32_QuickFixEngineering",
                )

                software_rows: list[dict[str, Any]] = []
                if settings.get("software_query", "light") == "light":
                    try:
                        software_rows = WMIEnrichmentService._query_rows(
                            services,
                            "SELECT Name, Version, Vendor FROM Win32Reg_AddRemovePrograms",
                        )
                    except Exception:
                        software_rows = []

                os_info = os_rows[0] if os_rows else {}
                system_info = system_rows[0] if system_rows else {}
                bios_info = bios_rows[0] if bios_rows else {}
                cpu_name = next(
                    (
                        normalize_text(row.get("Name"))
                        for row in cpu_rows
                        if normalize_text(row.get("Name"))
                    ),
                    None,
                )

                storage_total = sum(WMIEnrichmentService._to_int(row.get("Size")) for row in disk_rows)
                storage_free = sum(WMIEnrichmentService._to_int(row.get("FreeSpace")) for row in disk_rows)
                ram_gb = round(WMIEnrichmentService._to_int(system_info.get("TotalPhysicalMemory")) / (1024 ** 3), 1) if system_info.get("TotalPhysicalMemory") else None
                fqdn = WMIEnrichmentService._compose_fqdn(
                    normalize_text(os_info.get("CSName")),
                    normalize_text(system_info.get("Domain")),
                )

                return {
                    "collector": "impacket-dcom",
                    "collector_identity": {"username": username, "domain": domain},
                    "hostname": normalize_hostname(os_info.get("CSName")),
                    "fqdn": fqdn,
                    "os_name": normalize_text(os_info.get("Caption")),
                    "os_version": WMIEnrichmentService._compose_os_version(
                        normalize_text(os_info.get("Version")),
                        normalize_text(os_info.get("BuildNumber")),
                    ),
                    "manufacturer": normalize_text(system_info.get("Manufacturer")),
                    "model": normalize_text(system_info.get("Model")),
                    "serial": normalize_text(bios_info.get("SerialNumber")),
                    "bios_serial": normalize_text(bios_info.get("SerialNumber")),
                    "cpu": cpu_name,
                    "ram_gb": ram_gb,
                    "storage_total": storage_total or None,
                    "storage_free": storage_free or None,
                    "domain": normalize_text(system_info.get("Domain")),
                    "last_boot_at": WMIEnrichmentService._parse_cim_datetime(os_info.get("LastBootUpTime")),
                    "logged_on_user": normalize_text(system_info.get("UserName")),
                    "network_interfaces": [
                        {
                            "description": normalize_text(row.get("Description")),
                            "mac_address": normalize_text(row.get("MACAddress")),
                            "ip_addresses": row.get("IPAddress") if isinstance(row.get("IPAddress"), list) else [],
                            "dns_hostname": normalize_text(row.get("DNSHostName")),
                        }
                        for row in nic_rows
                    ],
                    "hotfixes": [
                        {
                            "id": normalize_text(row.get("HotFixID")),
                            "installed_on": normalize_text(row.get("InstalledOn")),
                        }
                        for row in hotfix_rows
                        if normalize_text(row.get("HotFixID"))
                    ],
                    "services": [
                        {
                            "name": normalize_text(row.get("Name")),
                            "state": normalize_text(row.get("State")),
                            "start_mode": normalize_text(row.get("StartMode")),
                        }
                        for row in service_rows
                        if normalize_text(row.get("Name"))
                    ],
                    "software": [
                        {
                            "name": normalize_text(row.get("Name")),
                            "version": normalize_text(row.get("Version")),
                            "publisher": normalize_text(row.get("Vendor")),
                        }
                        for row in software_rows
                        if normalize_text(row.get("Name"))
                    ],
                    "raw_ref": {
                        "os": os_rows,
                        "computer_system": system_rows,
                        "bios": bios_rows,
                        "processors": cpu_rows,
                        "logical_disks": disk_rows,
                        "network": nic_rows,
                        "hotfixes": hotfix_rows,
                        "services": service_rows[:50],
                        "software": software_rows[:100],
                    },
                }
            except Exception as exc:
                last_error = exc
            finally:
                try:
                    dcom.disconnect()
                except Exception:
                    pass

        if last_error is not None:
            raise last_error
        raise RuntimeError("wmi_authentication_failed")

    @staticmethod
    def _query_rows(services: Any, query: str) -> list[dict[str, Any]]:
        enumerator = services.ExecQuery(query)
        rows: list[dict[str, Any]] = []
        while True:
            try:
                item = enumerator.Next(0xFFFFFFFF, 1)[0]
            except Exception:
                break
            rows.append(WMIEnrichmentService._object_to_row(item))
        return rows

    @staticmethod
    def _object_to_row(item: Any) -> dict[str, Any]:
        row: dict[str, Any] = {}
        for key, value in (item.getProperties() or {}).items():
            row[str(key)] = WMIEnrichmentService._property_value(value)
        return row

    @staticmethod
    def _property_value(raw: Any) -> Any:
        if isinstance(raw, dict):
            value = raw.get("value")
        else:
            value = raw
        if isinstance(value, list):
            return [WMIEnrichmentService._property_value(item) for item in value]
        if isinstance(value, bytes):
            try:
                return value.decode("utf-8", errors="ignore")
            except Exception:
                return str(value)
        return value

    @staticmethod
    async def _persist_payload(db: AsyncSession, asset: Asset, payload: dict[str, Any]) -> None:
        stmt = insert(AssetInventoryEndpoint).values(
            asset_id=asset.id,
            source_system="wmi",
            environment="prod",
            tenant=asset.tenant,
            site=None,
            segment=asset.subnet,
            agent_id=asset.ip or str(asset.id),
            hostname=normalize_hostname(payload.get("hostname") or asset.hostname or asset.name),
            fqdn=normalize_text(payload.get("fqdn")),
            os_name=normalize_text(payload.get("os_name")),
            os_version=normalize_text(payload.get("os_version")),
            manufacturer=normalize_text(payload.get("manufacturer")),
            model=normalize_text(payload.get("model")),
            serial=normalize_text(payload.get("serial")),
            bios_serial=normalize_text(payload.get("bios_serial")),
            cpu=normalize_text(payload.get("cpu")),
            ram_gb=payload.get("ram_gb"),
            storage_total=payload.get("storage_total"),
            storage_free=payload.get("storage_free"),
            antivirus_name=normalize_text(payload.get("antivirus_name")),
            antivirus_status=normalize_text(payload.get("antivirus_status")),
            software_count=len(payload.get("software") or []),
            last_inventory_at=utcnow(),
            last_heartbeat_at=utcnow(),
            raw_ref=payload,
        )
        stmt = stmt.on_conflict_do_update(
            constraint="uq_asset_inventory_endpoint_asset_source",
            set_={
                "hostname": stmt.excluded.hostname,
                "fqdn": stmt.excluded.fqdn,
                "os_name": stmt.excluded.os_name,
                "os_version": stmt.excluded.os_version,
                "manufacturer": stmt.excluded.manufacturer,
                "model": stmt.excluded.model,
                "serial": stmt.excluded.serial,
                "bios_serial": stmt.excluded.bios_serial,
                "cpu": stmt.excluded.cpu,
                "ram_gb": stmt.excluded.ram_gb,
                "storage_total": stmt.excluded.storage_total,
                "storage_free": stmt.excluded.storage_free,
                "antivirus_name": stmt.excluded.antivirus_name,
                "antivirus_status": stmt.excluded.antivirus_status,
                "software_count": stmt.excluded.software_count,
                "last_inventory_at": stmt.excluded.last_inventory_at,
                "last_heartbeat_at": stmt.excluded.last_heartbeat_at,
                "raw_ref": stmt.excluded.raw_ref,
            },
        )
        await db.execute(stmt)

        for key in (
            "hostname",
            "fqdn",
            "os_name",
            "os_version",
            "manufacturer",
            "model",
            "serial",
            "bios_serial",
            "cpu",
            "domain",
            "last_boot_at",
            "logged_on_user",
        ):
            await FingerprintService.upsert_attribute_fact(
                db,
                asset_id=asset.id,
                namespace="wmi.system",
                attribute_key=key,
                attribute_value=payload.get(key),
                normalized_value=normalize_text(payload.get(key)),
                source_system="wmi",
                source_type="endpoint",
                source_record_uid=asset.ip,
                confidence_score=95,
                collected_at=utcnow(),
            )

        for index, nic in enumerate(payload.get("network_interfaces") or [], start=1):
            await FingerprintService.upsert_attribute_fact(
                db,
                asset_id=asset.id,
                namespace="wmi.network",
                attribute_key=f"nic.{index}",
                attribute_value=nic,
                normalized_value=normalize_text(nic.get("description") or nic.get("dns_hostname")),
                source_system="wmi",
                source_type="endpoint",
                source_record_uid=f"{asset.ip}:nic:{index}",
                confidence_score=95,
                collected_at=utcnow(),
            )
            await FingerprintService.upsert_identifier(
                db,
                asset_id=asset.id,
                identifier_type="mac",
                identifier_value_normalized=normalize_text(nic.get("mac_address")),
                source_type="endpoint",
                source_system="wmi",
                confidence_score=95,
            )

        for index, hotfix in enumerate(payload.get("hotfixes") or [], start=1):
            await FingerprintService.upsert_attribute_fact(
                db,
                asset_id=asset.id,
                namespace="wmi.hotfix",
                attribute_key=f"hotfix.{index}",
                attribute_value=hotfix,
                normalized_value=normalize_text(hotfix.get("id")),
                source_system="wmi",
                source_type="endpoint",
                source_record_uid=f"{asset.ip}:hotfix:{index}",
                confidence_score=95,
                collected_at=utcnow(),
            )

        existing = {
            (item.name, item.version or "")
            for item in (
                await db.execute(select(Software).where(Software.asset_id == asset.id))
            ).scalars().all()
        }
        for software in payload.get("software") or []:
            key = (normalize_text(software.get("name")), normalize_text(software.get("version")) or "")
            if not key[0] or key in existing:
                continue
            db.add(
                Software(
                    asset_id=asset.id,
                    name=key[0],
                    version=key[1],
                    publisher=normalize_text(software.get("publisher")) or "",
                )
            )
            existing.add(key)
        await db.commit()

    @staticmethod
    def _parse_cim_datetime(value: Any) -> str | None:
        text = normalize_text(value)
        if not text:
            return None
        match = re.match(
            r"^(?P<year>\d{4})(?P<month>\d{2})(?P<day>\d{2})(?P<hour>\d{2})(?P<minute>\d{2})(?P<second>\d{2})\.\d+(?P<offset>[+-]\d{3})$",
            text,
        )
        if not match:
            return text
        parts = match.groupdict()
        offset_minutes = int(parts["offset"])
        sign = 1 if offset_minutes >= 0 else -1
        offset_total_minutes = abs(offset_minutes)
        tz_hours = offset_total_minutes // 60
        tz_minutes = offset_total_minutes % 60
        suffix = f"{'+' if sign >= 0 else '-'}{tz_hours:02d}:{tz_minutes:02d}"
        return (
            f"{parts['year']}-{parts['month']}-{parts['day']}"
            f"T{parts['hour']}:{parts['minute']}:{parts['second']}{suffix}"
        )

    @staticmethod
    def _credential_candidates(credential: dict[str, Any], settings: dict[str, Any]) -> list[tuple[str, str]]:
        username = normalize_text(credential.get("username")) or ""
        domain = normalize_text(credential.get("domain") or settings.get("domain")) or ""
        upn_suffix = normalize_text(settings.get("upn_suffix"))
        candidates: list[tuple[str, str]] = []
        if username:
            candidates.append((username, domain))
        if username and "@" not in username and upn_suffix:
            candidates.append((f"{username}@{upn_suffix}", ""))
        if username and "@" in username:
            local = username.split("@", 1)[0]
            if local and domain:
                candidates.append((local, domain))

        deduped: list[tuple[str, str]] = []
        seen: set[tuple[str, str]] = set()
        for candidate in candidates:
            if candidate in seen:
                continue
            seen.add(candidate)
            deduped.append(candidate)
        return deduped

    @staticmethod
    def _compose_fqdn(hostname: str | None, domain: str | None) -> str | None:
        if hostname and domain and "." not in hostname:
            return f"{hostname}.{domain}".lower()
        return normalize_hostname(hostname)

    @staticmethod
    def _compose_os_version(version: str | None, build_number: str | None) -> str | None:
        version_text = normalize_text(version)
        build_text = normalize_text(build_number)
        if version_text and build_text:
            return f"{version_text} (build {build_text})"
        return version_text or build_text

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
    def _to_int(value: Any) -> int:
        try:
            return int(float(str(value).strip()))
        except Exception:
            return 0
