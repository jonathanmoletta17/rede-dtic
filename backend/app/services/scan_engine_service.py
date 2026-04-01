from __future__ import annotations

import asyncio
import ipaddress
import logging
import socket
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.asset import Asset
from app.models.observation import AssetIdentifier
from app.models.scan import ScanJob, ScanResult
from app.services.asset_match_service import AssetMatchService, AssetMatchSignals
from app.services.fingerprint_service import FingerprintService


logger = logging.getLogger(__name__)


@dataclass
class ParsedScanHost:
    ip: str
    hostname: str | None
    mac_address: str | None
    vendor: str | None
    raw_data: dict[str, Any]


@dataclass
class ParsedScanRun:
    hosts: list[ParsedScanHost]
    total_hosts: int
    up_hosts: int


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _coerce_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _normalize_text(value: str | None) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _normalize_lower(value: str | None) -> str | None:
    text = _normalize_text(value)
    if text is None:
        return None
    return text.lower()


def _normalize_ip(value: str | None) -> str | None:
    text = _normalize_text(value)
    if text is None:
        return None
    try:
        return str(ipaddress.ip_address(text))
    except ValueError:
        return None


def _normalize_mac(value: str | None) -> str | None:
    text = _normalize_lower(value)
    if text is None:
        return None
    normalized = text.replace(":", "").replace("-", "").replace(".", "")
    return normalized or None


def _derive_target_items(target: str, target_type: str) -> list[str]:
    normalized_target = _normalize_text(target) or ""
    normalized_type = (_normalize_text(target_type) or "subnet").lower()
    if normalized_type == "ip_list":
        return [item.strip() for item in normalized_target.split(",") if item.strip()]
    return [normalized_target]


def _iter_target_ips(target: str, target_type: str) -> list[str]:
    normalized_target = _normalize_text(target)
    normalized_type = (_normalize_text(target_type) or "subnet").lower()
    if not normalized_target:
        return []

    if normalized_type == "subnet":
        try:
            network = ipaddress.ip_network(normalized_target, strict=False)
            return [str(ip) for ip in network]
        except ValueError:
            return []

    if normalized_type == "ip_list":
        items: list[str] = []
        for item in normalized_target.split(","):
            normalized = _normalize_ip(item)
            if normalized:
                items.append(normalized)
        return items

    if normalized_type == "range":
        try:
            start_text, end_text = [part.strip() for part in normalized_target.split("-", 1)]
            if "." in start_text and "." not in end_text:
                octets = start_text.split(".")
                octets[-1] = end_text
                end_text = ".".join(octets)
            start_ip = ipaddress.ip_address(start_text)
            end_ip = ipaddress.ip_address(end_text)
            if start_ip.version != end_ip.version or int(end_ip) < int(start_ip):
                return []
            return [str(ipaddress.ip_address(value)) for value in range(int(start_ip), int(end_ip) + 1)]
        except Exception:
            return []

    return []


def _tcp_probe_ports(profile: str) -> list[int]:
    normalized = (_normalize_text(profile) or "standard").lower()
    if normalized == "quick":
        return [80, 443]
    if normalized == "deep":
        return [22, 53, 80, 135, 139, 161, 389, 443, 445, 3389]
    return [22, 80, 135, 443, 445, 3389]


def estimate_target_host_count(target: str, target_type: str) -> int | None:
    normalized_target = _normalize_text(target)
    normalized_type = (_normalize_text(target_type) or "subnet").lower()
    if not normalized_target:
        return None

    try:
        if normalized_type == "subnet":
            return int(ipaddress.ip_network(normalized_target, strict=False).num_addresses)
        if normalized_type == "ip_list":
            return len([item for item in normalized_target.split(",") if item.strip()])
        if normalized_type == "range":
            start_text, end_text = [part.strip() for part in normalized_target.split("-", 1)]
            if "." in start_text and "." not in end_text:
                octets = start_text.split(".")
                octets[-1] = end_text
                end_text = ".".join(octets)
            start_ip = ipaddress.ip_address(start_text)
            end_ip = ipaddress.ip_address(end_text)
            if start_ip.version != end_ip.version or int(end_ip) < int(start_ip):
                return None
            return int(end_ip) - int(start_ip) + 1
    except Exception:
        return None

    return None


def derive_subnet_label(ip_value: str | None, target: str, target_type: str) -> str | None:
    normalized_ip = _normalize_ip(ip_value)
    if normalized_ip is None:
        return None
    normalized_target = _normalize_text(target)
    normalized_type = (_normalize_text(target_type) or "subnet").lower()
    if normalized_type == "subnet" and normalized_target:
        try:
            network = ipaddress.ip_network(normalized_target, strict=False)
            if ipaddress.ip_address(normalized_ip) in network:
                return str(network)
        except ValueError:
            return None
    return None


def is_target_host_count_allowed(target: str, target_type: str) -> bool:
    estimated_hosts = estimate_target_host_count(target, target_type)
    if estimated_hosts is None:
        return True
    return estimated_hosts <= max(1, int(settings.SCAN_MAX_TARGET_HOSTS))


def get_target_host_count_limit() -> int:
    return max(1, int(settings.SCAN_MAX_TARGET_HOSTS))


class NetworkScanEngineService:
    SOURCE_SYSTEM = "network_scan"
    DISCOVERY_METHOD = "scan_network"

    @classmethod
    async def execute_scan_job(cls, db: AsyncSession, scan_id: int) -> dict[str, Any]:
        job = (
            await db.execute(select(ScanJob).where(ScanJob.id == scan_id))
        ).scalar_one_or_none()
        if job is None:
            raise ValueError(f"Scan job {scan_id} not found")

        now = _utc_now()
        estimated_hosts = estimate_target_host_count(job.target, job.target_type or "subnet")
        job.status = "running"
        job.started_at = now
        job.error_message = None
        if estimated_hosts is not None:
            job.total_hosts = estimated_hosts
        job.progress = 1.0
        await db.commit()

        try:
            backend = (settings.SCAN_DISCOVERY_BACKEND or "ping").strip().lower()
            parsed = await cls._run_scan(job, backend=backend)
            hosts_success = 0
            hosts_denied = 0
            discovered_assets: set[int] = set()
            discovered_ips: set[str] = set()
            for host in parsed.hosts:
                asset, _created = await cls._persist_host(db, job, host, observed_at=now)
                if asset is not None:
                    hosts_success += 1
                    discovered_assets.add(int(asset.id))
                else:
                    hosts_denied += 1
                discovered_ips.add(host.ip)

            job.status = "completed"
            job.finished_at = _utc_now()
            job.total_hosts = parsed.total_hosts or estimated_hosts or len(parsed.hosts)
            job.scanned_hosts = job.total_hosts
            job.alive_hosts = parsed.up_hosts
            job.hosts_success = hosts_success
            job.hosts_denied = hosts_denied
            job.progress = 100.0
            await db.commit()
            return {
                "status": "completed",
                "scan_id": scan_id,
                "total_hosts": int(job.total_hosts or 0),
                "alive_hosts": int(job.alive_hosts or 0),
                "hosts_success": int(job.hosts_success or 0),
                "hosts_denied": int(job.hosts_denied or 0),
                "distinct_assets": len(discovered_assets),
                "distinct_ips": len(discovered_ips),
                "backend": backend,
            }
        except Exception as exc:
            logger.exception("scan_job_failed id=%s target=%s", scan_id, job.target)
            job.status = "failed"
            job.finished_at = _utc_now()
            job.error_message = str(exc)[:2000]
            job.progress = 100.0
            await db.commit()
            raise

    @classmethod
    async def _run_scan(cls, job: ScanJob, *, backend: str) -> ParsedScanRun:
        if backend == "nmap":
            return await cls._run_nmap(job)
        return await cls._run_ping_scan(job)

    @classmethod
    async def _run_nmap(cls, job: ScanJob) -> ParsedScanRun:
        command = cls._build_command(job)
        logger.info("scan_job %s: executing %s", job.id, " ".join(command))
        process = await asyncio.create_subprocess_exec(
            *command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        timeout_seconds = max(30, int(settings.SCAN_NMAP_TIMEOUT_SECONDS))
        try:
            stdout_bytes, stderr_bytes = await asyncio.wait_for(process.communicate(), timeout=timeout_seconds)
        except asyncio.TimeoutError as exc:
            process.kill()
            await process.communicate()
            raise TimeoutError(f"nmap timed out after {timeout_seconds}s") from exc

        stdout = stdout_bytes.decode("utf-8", errors="replace")
        stderr = stderr_bytes.decode("utf-8", errors="replace").strip()
        if process.returncode != 0:
            raise RuntimeError(f"nmap failed with exit code {process.returncode}: {stderr or 'no stderr'}")
        if not stdout.strip():
            raise RuntimeError("nmap returned empty XML output")
        parsed = cls._parse_nmap_xml(stdout)
        if stderr:
            logger.info("scan_job %s: nmap stderr=%s", job.id, stderr)
        return parsed

    @classmethod
    async def _run_ping_scan(cls, job: ScanJob) -> ParsedScanRun:
        target_ips = _iter_target_ips(job.target, job.target_type or "subnet")
        if not target_ips:
            raise RuntimeError(f"Unable to expand target into probeable IPs: {job.target}")

        timeout_seconds = max(1, int(settings.SCAN_PING_TIMEOUT_SECONDS))
        concurrency = max(1, int(settings.SCAN_PING_CONCURRENCY))
        resolve_dns = bool((job.config or {}).get("resolve_dns", False))
        semaphore = asyncio.Semaphore(concurrency)

        async def probe(ip_value: str) -> ParsedScanHost | None:
            async with semaphore:
                return await cls._probe_host_ping(
                    ip_value,
                    profile=job.profile or "standard",
                    timeout_seconds=timeout_seconds,
                    resolve_dns=resolve_dns,
                )

        results = await asyncio.gather(*(probe(ip_value) for ip_value in target_ips))
        hosts = [item for item in results if item is not None]
        return ParsedScanRun(
            hosts=hosts,
            total_hosts=len(target_ips),
            up_hosts=len(hosts),
        )

    @classmethod
    async def _probe_host_ping(
        cls,
        ip_value: str,
        *,
        profile: str,
        timeout_seconds: int,
        resolve_dns: bool,
    ) -> ParsedScanHost | None:
        alive_reason = None
        if sys.platform == "win32":
            ping_cmd = ["ping", "-n", "1", "-w", str(timeout_seconds * 1000), ip_value]
        else:
            ping_cmd = ["ping", "-c", "1", "-W", str(timeout_seconds), ip_value]
            
        ping_process = await asyncio.create_subprocess_exec(
            *ping_cmd,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        ping_returncode = await ping_process.wait()
        if ping_returncode == 0:
            alive_reason = "icmp_reply"

        if alive_reason is None:
            for port in _tcp_probe_ports(profile):
                probe = await cls._probe_tcp_port(ip_value, port)
                if probe:
                    alive_reason = f"tcp:{port}"
                    break

        if alive_reason is None:
            return None

        hostname = None
        if resolve_dns or (_normalize_text(profile) or "standard").lower() == "deep":
            hostname = await cls._resolve_reverse_dns(ip_value)

        return ParsedScanHost(
            ip=ip_value,
            hostname=hostname,
            mac_address=None,
            vendor=None,
            raw_data={
                "backend": "ping",
                "alive_reason": alive_reason,
            },
        )

    @classmethod
    async def _probe_tcp_port(cls, ip_value: str, port: int) -> bool:
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(ip_value, port),
                timeout=max(0.2, float(settings.SCAN_TCP_PROBE_TIMEOUT_SECONDS)),
            )
            writer.close()
            await writer.wait_closed()
            return True
        except ConnectionRefusedError:
            return True
        except (asyncio.TimeoutError, OSError):
            return False

    @classmethod
    async def _resolve_reverse_dns(cls, ip_value: str) -> str | None:
        try:
            hostname, _, _ = await asyncio.to_thread(socket.gethostbyaddr, ip_value)
            return _normalize_lower(hostname)
        except Exception:
            return None

    @classmethod
    def _build_command(cls, job: ScanJob) -> list[str]:
        command = [
            "nmap",
            "-sn",
            "-oX",
            "-",
            "--stats-every",
            "10s",
            "--max-retries",
            "1",
            "--host-timeout",
            settings.SCAN_NMAP_HOST_TIMEOUT,
        ]

        profile = (_normalize_text(job.profile) or "standard").lower()
        if profile == "quick":
            command.extend(["-PE", "-PR", "-n"])
        elif profile == "deep":
            command.extend(
                [
                    "-PE",
                    "-PP",
                    "-PM",
                    "-PS22,80,135,139,443,445,3389",
                    "-PA80,135,139,443,445,3389",
                    "-PU53,67,161",
                    "-n",
                ]
            )
        else:
            command.extend(
                [
                    "-PE",
                    "-PP",
                    "-PM",
                    "-PS22,80,135,443,445,3389",
                    "-PA80,135,139,443,445,3389",
                    "-n",
                ]
            )

        config = job.config if isinstance(job.config, dict) else {}
        if bool(config.get("resolve_dns")):
            command = [item for item in command if item != "-n"]
        command.extend(_derive_target_items(job.target, job.target_type or "subnet"))
        return command

    @classmethod
    def _parse_nmap_xml(cls, xml_text: str) -> ParsedScanRun:
        root = ET.fromstring(xml_text)
        hosts: list[ParsedScanHost] = []
        for host_node in root.findall("host"):
            state = host_node.find("status")
            if state is None or state.get("state") != "up":
                continue

            ip_value = None
            mac_address = None
            vendor = None
            addresses: list[dict[str, str | None]] = []
            for address_node in host_node.findall("address"):
                addr = _normalize_text(address_node.get("addr"))
                addr_type = _normalize_text(address_node.get("addrtype"))
                if addr is not None and addr_type in {"ipv4", "ipv6"} and ip_value is None:
                    ip_value = addr
                if addr is not None and addr_type == "mac" and mac_address is None:
                    mac_address = addr
                    vendor = _normalize_text(address_node.get("vendor"))
                addresses.append(
                    {
                        "addr": addr,
                        "addrtype": addr_type,
                        "vendor": _normalize_text(address_node.get("vendor")),
                    }
                )

            ip_value = _normalize_ip(ip_value)
            if ip_value is None:
                continue

            hostnames = []
            for hostname_node in host_node.findall("./hostnames/hostname"):
                hostnames.append(
                    {
                        "name": _normalize_text(hostname_node.get("name")),
                        "type": _normalize_text(hostname_node.get("type")),
                    }
                )
            hostname = None
            for entry in hostnames:
                if entry.get("name"):
                    hostname = entry["name"]
                    break

            hosts.append(
                ParsedScanHost(
                    ip=ip_value,
                    hostname=hostname,
                    mac_address=_normalize_mac(mac_address),
                    vendor=vendor,
                    raw_data={
                        "addresses": addresses,
                        "hostnames": hostnames,
                        "status_reason": _normalize_text(state.get("reason")),
                    },
                )
            )

        hosts_node = root.find("./runstats/hosts")
        total_hosts = len(hosts)
        if hosts_node is not None:
            try:
                total_hosts = int(hosts_node.get("total") or total_hosts)
            except ValueError:
                total_hosts = len(hosts)
        return ParsedScanRun(hosts=hosts, total_hosts=total_hosts, up_hosts=len(hosts))

    @classmethod
    async def _persist_host(
        cls,
        db: AsyncSession,
        job: ScanJob,
        host: ParsedScanHost,
        *,
        observed_at: datetime,
    ) -> tuple[Asset | None, bool]:
        hostname_key = _normalize_lower(host.hostname)
        match = await AssetMatchService.resolve_asset(
            db,
            AssetMatchSignals(
                primary_ip=host.ip,
                mac_address=host.mac_address,
                hostname=hostname_key,
                fqdn=hostname_key if hostname_key and "." in hostname_key else None,
                asset_hint=hostname_key,
                tenant=settings.SCAN_DEFAULT_TENANT or settings.AD_LDAP_TENANT or None,
                source=host.protocol or "nmap",
            ),
        )

        asset = match.asset
        created = False
        if asset is None:
            backend = str(host.raw_data.get("backend") or "network").strip().lower()
            asset = Asset(
                ip=host.ip,
                hostname=hostname_key,
                name=hostname_key or host.ip,
                mac_address=host.mac_address,
                manufacturer=host.vendor,
                tenant=settings.SCAN_DEFAULT_TENANT or settings.AD_LDAP_TENANT or None,
                source=cls.SOURCE_SYSTEM,
                discovery_method=f"scan_{backend}",
                device_type="unknown",
                subnet=derive_subnet_label(host.ip, job.target, job.target_type or "subnet"),
                first_seen=observed_at,
                last_seen=observed_at,
                is_online=True,
                network_type="active_scan",
                full_metadata={
                    "network_scan": {
                        "scan_job_id": job.id,
                        "target": job.target,
                        "profile": job.profile,
                        "observed_at": observed_at.isoformat(),
                        "raw": host.raw_data,
                    }
                },
            )
            db.add(asset)
            await db.flush()
            created = True
        else:
            cls._enrich_asset(asset, job, host, observed_at=observed_at)

        await cls._upsert_identifiers(db, asset.id, job, host, observed_at=observed_at)
        await FingerprintService.ensure_collection_state_for_asset(db, asset, commit=False)
        await db.flush()

        db.add(
            ScanResult(
                scan_id=job.id,
                asset_id=asset.id if asset is not None else None,
                ip=host.ip,
                hostname=host.hostname,
                status="alive",
                method=str(host.raw_data.get("backend") or "network_scan"),
                protocol_used=str(host.raw_data.get("alive_reason") or "unknown"),
                raw_data=host.raw_data,
                details="created_network_scan_asset" if created else (match.reason if match.asset else "network_scan"),
            )
        )
        return asset, created

    @classmethod
    def _enrich_asset(
        cls,
        asset: Asset,
        job: ScanJob,
        host: ParsedScanHost,
        *,
        observed_at: datetime,
    ) -> None:
        if not asset.ip:
            asset.ip = host.ip
        if host.mac_address and not asset.mac_address:
            asset.mac_address = host.mac_address
        hostname_key = _normalize_lower(host.hostname)
        if hostname_key and not asset.hostname:
            asset.hostname = hostname_key
        if hostname_key and not asset.name:
            asset.name = hostname_key
        if not asset.manufacturer and host.vendor:
            asset.manufacturer = host.vendor
        if not asset.discovery_method:
            backend = str(host.raw_data.get("backend") or "network").strip().lower()
            asset.discovery_method = f"scan_{backend}"
        if not asset.network_type:
            asset.network_type = "active_scan"
        if not asset.subnet:
            asset.subnet = derive_subnet_label(host.ip, job.target, job.target_type or "subnet")
        asset.is_online = True
        current_last_seen = _coerce_utc(asset.last_seen)
        if current_last_seen is None or observed_at >= current_last_seen:
            asset.last_seen = observed_at
        metadata = dict(asset.full_metadata or {})
        metadata["network_scan"] = {
            "scan_job_id": job.id,
            "target": job.target,
            "profile": job.profile,
            "observed_at": observed_at.isoformat(),
            "raw": host.raw_data,
        }
        asset.full_metadata = metadata

    @classmethod
    async def _upsert_identifiers(
        cls,
        db: AsyncSession,
        asset_id: int,
        job: ScanJob,
        host: ParsedScanHost,
        *,
        observed_at: datetime,
    ) -> None:
        entries: list[tuple[str, str, int]] = [("ip", host.ip, 90)]
        if host.mac_address:
            entries.append(("mac", host.mac_address, 95))
        hostname_key = _normalize_lower(host.hostname)
        if hostname_key:
            entries.append(("hostname", hostname_key, 70))
            if "." in hostname_key:
                entries.append(("fqdn", hostname_key, 75))

        seen_keys: set[tuple[str, str]] = set()
        for identifier_type, value, confidence in entries:
            key = (identifier_type, value)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            existing = (
                await db.execute(
                    select(AssetIdentifier).where(
                        AssetIdentifier.asset_id == asset_id,
                        AssetIdentifier.identifier_type == identifier_type,
                        AssetIdentifier.identifier_value_normalized == value,
                        AssetIdentifier.source_system == cls.SOURCE_SYSTEM,
                    )
                )
            ).scalar_one_or_none()
            if existing:
                existing.last_seen = observed_at
                existing.is_active = True
                existing.confidence_score = max(int(existing.confidence_score or 0), confidence)
                continue

            db.add(
                AssetIdentifier(
                    asset_id=asset_id,
                    identifier_type=identifier_type,
                    identifier_value_normalized=value,
                    source_type="network_scan",
                    source_system=cls.SOURCE_SYSTEM,
                    confidence_score=confidence,
                    is_primary=identifier_type in {"ip", "mac"},
                    is_active=True,
                    first_seen=observed_at,
                    last_seen=observed_at,
                    metadata_json={
                        "scan_job_id": job.id,
                        "target": job.target,
                        "profile": job.profile,
                    },
                )
            )
