from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from ipaddress import ip_address

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.asset import Asset
from app.models.observation import (
    AssetIdentifier,
    AssetObservation,
    ObservedAsset,
    ObservedAssetLink,
)
from app.services.asset_match_service import AssetMatchService, AssetMatchSignals
from app.services.fingerprint_service import FingerprintService
from app.services.observation_context_service import (
    ObservationContextService,
    ResolvedObservationContext,
)
from app.schemas.observation import (
    DhcpLeaseObservationIn,
    DnsObservationIn,
    FlowObservationIn,
    AuthObservationIn,
    ObservationBatchResult,
)


ObservationInput = FlowObservationIn | DhcpLeaseObservationIn | DnsObservationIn | AuthObservationIn

logger = logging.getLogger(__name__)


@dataclass
class AssetSignals:
    primary_ip: str | None
    secondary_ip: str | None
    mac_address: str | None
    hostname: str | None
    fqdn: str | None
    asset_hint: str | None
    source: str = "unknown"


@dataclass
class MatchResult:
    asset: Asset | None
    status: str
    confidence: int
    reason: str
    created_asset: bool = False


@dataclass
class ObservedFingerprint:
    key: str
    fingerprint_type: str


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


def _normalize_mac(value: str | None) -> str | None:
    text = _normalize_lower(value)
    if text is None:
        return None
    normalized = text.replace(":", "").replace("-", "").replace(".", "")
    return normalized or None


def _normalize_ip(value: str | None) -> str | None:
    text = _normalize_text(value)
    if text is None:
        return None
    try:
        return str(ip_address(text))
    except ValueError:
        return None


def _is_private_ip(value: str | None) -> bool:
    normalized = _normalize_ip(value)
    if normalized is None:
        return False
    return ip_address(normalized).is_private


def _build_record_uid(payload: ObservationInput) -> str:
    if payload.source_record_uid:
        return payload.source_record_uid

    if isinstance(payload, FlowObservationIn):
        parts = [
            payload.source_system,
            payload.tenant or "",
            payload.observed_at.isoformat(),
            payload.src_ip,
            str(payload.src_port or ""),
            payload.dst_ip,
            str(payload.dst_port or ""),
            payload.protocol or "",
            payload.action or "",
        ]
    elif isinstance(payload, DhcpLeaseObservationIn):
        parts = [
            payload.source_system,
            payload.tenant or "",
            payload.observed_at.isoformat(),
            payload.ip,
            payload.mac_address,
            payload.lease_state or "",
            payload.hostname or "",
        ]
    elif isinstance(payload, AuthObservationIn):
        parts = [
            payload.source_system,
            payload.tenant or "",
            payload.observed_at.isoformat(),
            payload.username,
            payload.auth_event_type,
            payload.ip_address or "",
        ]
    else:
        parts = [
            payload.source_system,
            payload.tenant or "",
            payload.observed_at.isoformat(),
            payload.client_ip or "",
            payload.query_name,
            payload.record_type,
            ",".join(payload.response_ips),
        ]

    digest = hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()
    return f"synthetic:{payload.source_type}:{digest}"


def _extract_asset_signals(payload: ObservationInput) -> AssetSignals:
    if isinstance(payload, AuthObservationIn):
        return AssetSignals(
            primary_ip=payload.ip_address,
            secondary_ip=None,
            mac_address=None,
            hostname=payload.hostname,
            fqdn=None,
            asset_hint=payload.hostname or payload.ip_address,
            source="auth",
        )

    if isinstance(payload, FlowObservationIn):
        src_ip = _normalize_ip(payload.src_ip)
        dst_ip = _normalize_ip(payload.dst_ip)

        primary_ip: str | None = None
        secondary_ip: str | None = None
        if _is_private_ip(src_ip) and not _is_private_ip(dst_ip):
            primary_ip = src_ip
            secondary_ip = dst_ip
        elif _is_private_ip(dst_ip) and not _is_private_ip(src_ip):
            primary_ip = dst_ip
            secondary_ip = src_ip
        elif _is_private_ip(src_ip):
            primary_ip = src_ip
            secondary_ip = dst_ip
        else:
            secondary_ip = dst_ip or src_ip

        return AssetSignals(
            primary_ip=primary_ip,
            secondary_ip=secondary_ip,
            mac_address=_normalize_mac(payload.mac_address),
            hostname=_normalize_lower(payload.hostname or payload.asset_hint),
            fqdn=_normalize_lower(payload.fqdn),
            asset_hint=_normalize_lower(payload.asset_hint),
        )

    if isinstance(payload, DhcpLeaseObservationIn):
        return AssetSignals(
            primary_ip=_normalize_ip(payload.ip),
            secondary_ip=_normalize_ip(payload.server_ip or payload.relay_ip),
            mac_address=_normalize_mac(payload.mac_address),
            hostname=_normalize_lower(payload.hostname or payload.asset_hint),
            fqdn=_normalize_lower(payload.fqdn),
            asset_hint=_normalize_lower(payload.asset_hint),
        )

    return AssetSignals(
        primary_ip=_normalize_ip(payload.client_ip),
        secondary_ip=_normalize_ip(payload.response_ips[0]) if payload.response_ips else None,
        mac_address=None,
        hostname=_normalize_lower(payload.hostname or payload.asset_hint),
        fqdn=_normalize_lower(payload.fqdn),
        asset_hint=_normalize_lower(payload.asset_hint),
    )


def _context_candidate_ips(payload: ObservationInput, signals: AssetSignals) -> list[str]:
    candidates: list[str] = []
    if signals.primary_ip:
        candidates.append(signals.primary_ip)
    if signals.secondary_ip:
        candidates.append(signals.secondary_ip)

    if isinstance(payload, FlowObservationIn):
        for value in [payload.src_ip, payload.dst_ip]:
            normalized = _normalize_ip(value)
            if normalized:
                candidates.append(normalized)
    elif isinstance(payload, DhcpLeaseObservationIn):
        for value in [payload.ip, payload.server_ip, payload.relay_ip]:
            normalized = _normalize_ip(value)
            if normalized:
                candidates.append(normalized)
    elif isinstance(payload, AuthObservationIn):
        normalized = _normalize_ip(payload.ip_address)
        if normalized:
            candidates.append(normalized)
    else:
        for value in [payload.client_ip, *(payload.response_ips or [])]:
            normalized = _normalize_ip(value)
            if normalized:
                candidates.append(normalized)

    deduped: list[str] = []
    seen: set[str] = set()
    for ip_value in candidates:
        if ip_value in seen:
            continue
        seen.add(ip_value)
        deduped.append(ip_value)
    return deduped


def _build_observed_fingerprint(
    payload: ObservationInput,
    signals: AssetSignals,
) -> ObservedFingerprint:
    tenant_key = _normalize_lower(payload.tenant) or "global"
    if signals.mac_address:
        return ObservedFingerprint(
            key=f"{tenant_key}|mac:{signals.mac_address}",
            fingerprint_type="mac",
        )
    if signals.primary_ip:
        return ObservedFingerprint(
            key=f"{tenant_key}|ip:{signals.primary_ip}",
            fingerprint_type="ip",
        )
    if signals.fqdn:
        return ObservedFingerprint(
            key=f"{tenant_key}|fqdn:{signals.fqdn}",
            fingerprint_type="fqdn",
        )
    if signals.hostname:
        return ObservedFingerprint(
            key=f"{tenant_key}|hostname:{signals.hostname}",
            fingerprint_type="hostname",
        )
    if signals.asset_hint:
        return ObservedFingerprint(
            key=f"{tenant_key}|asset_hint:{signals.asset_hint}",
            fingerprint_type="asset_hint",
        )

    digest = hashlib.sha1(
        f"{payload.source_system}|{payload.source_type}|{payload.observed_at.isoformat()}|{payload.source_record_uid}".encode(
            "utf-8"
        )
    ).hexdigest()
    return ObservedFingerprint(
        key=f"{tenant_key}|synthetic:{digest}",
        fingerprint_type="synthetic",
    )


class ObservationIngestService:
    @staticmethod
    def _link_match_type(match: MatchResult) -> str:
        reason = (match.reason or "").lower()
        if match.status == "ambiguous":
            return "ambiguous"
        if "identifier_ip" in reason or "asset_ip" in reason or "interface_ip" in reason:
            return "exact_ip"
        if "identifier_mac" in reason or "asset_mac" in reason or "interface_mac" in reason:
            return "exact_mac"
        if "identifier_hostname" in reason or "asset_hostname" in reason or "identifier_fqdn" in reason:
            return "exact_hostname"
        if "created_placeholder_asset" in reason:
            return "heuristic"
        return "heuristic"

    @classmethod
    async def ingest_flow_batch(
        cls, db: AsyncSession, payloads: list[FlowObservationIn]
    ) -> ObservationBatchResult:
        return await cls._ingest_batch(db, payloads, "flow")

    @classmethod
    async def ingest_dhcp_batch(
        cls, db: AsyncSession, payloads: list[DhcpLeaseObservationIn]
    ) -> ObservationBatchResult:
        return await cls._ingest_batch(db, payloads, "dhcp")

    @classmethod
    async def ingest_dns_batch(
        cls, db: AsyncSession, payloads: list[DnsObservationIn]
    ) -> ObservationBatchResult:
        return await cls._ingest_batch(db, payloads, "dns")

    @classmethod
    async def ingest_auth_batch(
        cls, db: AsyncSession, payloads: list[AuthObservationIn]
    ) -> ObservationBatchResult:
        return await cls._ingest_batch(db, payloads, "auth")

    @classmethod
    async def _ingest_batch(
        cls,
        db: AsyncSession,
        payloads: list[ObservationInput],
        source_type: str,
    ) -> ObservationBatchResult:
        stats = {
            "processed": 0,
            "created": 0,
            "duplicates": 0,
            "matched": 0,
            "ambiguous": 0,
            "unresolved": 0,
            "created_assets": 0,
            "errors": 0,
        }

        for payload in payloads:
            stats["processed"] += 1
            try:
                async with db.begin_nested():
                    result = await cls._ingest_one(db, payload)
                    if result == "duplicate":
                        stats["duplicates"] += 1
                    else:
                        stats["created"] += 1
                        stats[result.status] += 1
                        if result.created_asset:
                            stats["created_assets"] += 1
            except Exception:
                logger.exception(
                    "observation_ingest_failed source_type=%s source_system=%s",
                    payload.source_type,
                    payload.source_system,
                )
                stats["errors"] += 1

        await db.commit()
        return ObservationBatchResult(
            source_type=source_type,
            processed=stats["processed"],
            created=stats["created"],
            duplicates=stats["duplicates"],
            matched=stats["matched"],
            ambiguous=stats["ambiguous"],
            unresolved=stats["unresolved"],
            created_assets=stats["created_assets"],
            errors=stats["errors"],
            ingested_at=_utc_now(),
        )

    @classmethod
    async def _ingest_one(cls, db: AsyncSession, payload: ObservationInput) -> MatchResult | str:
        record_uid = _build_record_uid(payload)
        duplicate = (
            await db.execute(
                select(AssetObservation.id).where(
                    AssetObservation.source_system == payload.source_system,
                    AssetObservation.source_record_uid == record_uid,
                )
            )
        ).scalar_one_or_none()
        if duplicate is not None:
            return "duplicate"

        from app.services.asset_service import AssetService
        
        signals = _extract_asset_signals(payload)
        
        # Unified Asset Resolution & Creation
        asset = None
        if payload.environment == "prod":
            asset = await AssetService.get_or_create_asset(
                db, 
                AssetMatchSignals(
                    primary_ip=signals.primary_ip,
                    secondary_ip=signals.secondary_ip,
                    mac_address=signals.mac_address,
                    hostname=signals.hostname,
                    fqdn=signals.fqdn,
                    asset_hint=signals.asset_hint,
                    tenant=payload.tenant,
                    source=signals.source
                )
            )
        
        # Build a match object for compatibility with downstream logic
        match = MatchResult(
            asset=asset,
            status="matched" if asset else "unresolved",
            confidence=95 if asset else 0,
            reason="unified_factory"
        )

        if match.asset is not None:
            cls._enrich_asset(match.asset, payload, signals)
            await cls._upsert_identifiers(db, match.asset.id, payload, signals)
            await FingerprintService.ensure_collection_state_for_asset(db, match.asset, commit=False)

        resolved_context = await ObservationContextService.resolve_context(
            db,
            environment=payload.environment,
            tenant=payload.tenant,
            payload_site=payload.site,
            payload_segment=payload.segment,
            sensor_id=payload.sensor_id,
            source_system=payload.source_system,
            candidate_ips=_context_candidate_ips(payload, signals),
        )
        observed_asset = await cls._upsert_observed_asset(
            db,
            payload=payload,
            signals=signals,
            resolved_context=resolved_context,
        )
        if observed_asset and match.asset is not None:
            # Flush state updates before the link lookup to avoid query-triggered autoflush
            # competing with another ingest transaction on the same observed asset row.
            await db.flush()
            await cls._upsert_observed_asset_link(
                db,
                observed_asset_id=int(observed_asset.id),
                asset_id=int(match.asset.id),
                match_type=cls._link_match_type(match),
                confidence=match.confidence,
                observed_at=payload.observed_at,
                payload=payload,
            )

        observation = cls._build_observation(payload, record_uid, signals, match, resolved_context)
        db.add(observation)
        
        # Real-time Security State & Alerting for Auth Events
        if isinstance(payload, AuthObservationIn):
            from app.services.identity_service import IdentityService
            from app.schemas.user_identity import UserIdentitySignals, UserSessionUpdate
            
            # Reconcile user
            identity = await IdentityService.handle_user_signal(
                db, 
                UserIdentitySignals(
                    username=payload.username, 
                    tenant=payload.tenant,
                    source="auth"
                )
            )
            
            # Update counters & Risk
            status = "locked" if payload.auth_event_type == "account_locked" else "active"
            if payload.auth_event_type == "logon_failure":
                identity.risk_score = min((identity.risk_score or 0) + 15, 100)
            elif payload.auth_event_type == "account_locked":
                identity.risk_score = 100 # Maximum risk
            
            db.add(identity) # Explicit add to ensure risk_score is tracked
            await IdentityService.update_security_state(
                db, 
                identity.id,
                UserSessionUpdate(
                    username=payload.username,
                    ip_address=payload.ip_address or "0.0.0.0",
                    status=status,
                    last_logon=payload.observed_at if payload.auth_event_type == "logon_success" else None,
                    lockout_at=payload.observed_at if status == "locked" else None
                )
            )
            
            # Immediate Alerting
            if payload.auth_event_type in ["logon_failure", "account_locked"]:
                from app.models.security import Alert
                severity = "critical" if payload.auth_event_type == "account_locked" else "warning"
                alert = Alert(
                    title=f"Segurança de Identidade: {payload.auth_event_type.replace('_', ' ').title()}",
                    description=f"Usuario {payload.username} em {payload.ip_address or 'desconhecido'}. Razao: {payload.reason or 'N/A'}",
                    severity=severity,
                    rule_name="auth_engine",
                    identity_id=identity.id,
                    asset_id=match.asset.id if match.asset else None,
                    is_resolved=False,
                    environment=payload.environment or "prod"
                )
                db.add(alert)

        await db.flush()
        return match

    @classmethod
    def _enrich_asset(cls, asset: Asset, payload: ObservationInput, signals: AssetSignals) -> None:
        if payload.environment != "prod":
            return
        if not asset.tenant and payload.tenant:
            asset.tenant = payload.tenant
        if not asset.source:
            asset.source = payload.source_system
        if not asset.discovery_method:
            asset.discovery_method = f"observation_{payload.source_type}"
        if signals.primary_ip and not asset.ip:
            asset.ip = signals.primary_ip
        if signals.mac_address and not asset.mac_address:
            asset.mac_address = signals.mac_address
        hostname = signals.hostname or signals.asset_hint
        if hostname and not asset.hostname:
            asset.hostname = hostname
        if hostname and not asset.name:
            asset.name = hostname
        last_seen = _coerce_utc(asset.last_seen)
        observed_at = _coerce_utc(payload.observed_at)
        if last_seen is None or (observed_at is not None and observed_at > last_seen):
            asset.last_seen = payload.observed_at

    @classmethod
    async def _upsert_identifiers(
        cls,
        db: AsyncSession,
        asset_id: int,
        payload: ObservationInput,
        signals: AssetSignals,
    ) -> None:
        entries: list[tuple[str, str, int]] = []

        if signals.primary_ip:
            entries.append(("ip", signals.primary_ip, 85))
        if signals.mac_address:
            entries.append(("mac", signals.mac_address, 95))
        if signals.hostname:
            entries.append(("hostname", signals.hostname, 65))
        if signals.fqdn:
            entries.append(("fqdn", signals.fqdn, 70))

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
                        AssetIdentifier.source_system == payload.source_system,
                    )
                )
            ).scalar_one_or_none()

            if existing:
                existing.last_seen = payload.observed_at
                existing.is_active = bool(existing.is_active) or payload.environment == "prod"
                existing.confidence_score = max(existing.confidence_score or 0, confidence)
                continue

            db.add(
                AssetIdentifier(
                    asset_id=asset_id,
                    identifier_type=identifier_type,
                    identifier_value_normalized=value,
                    source_type=payload.source_type,
                    source_system=payload.source_system,
                    confidence_score=confidence,
                    is_active=payload.environment == "prod",
                    is_primary=identifier_type in {"ip", "mac"} and not any(
                        item[0] == identifier_type for item in seen_keys if item != key
                    ),
                    first_seen=payload.observed_at,
                    last_seen=payload.observed_at,
                    metadata_json={
                        "environment": payload.environment,
                        "tenant": payload.tenant,
                    },
                )
            )

    @classmethod
    async def _upsert_observed_asset(
        cls,
        db: AsyncSession,
        *,
        payload: ObservationInput,
        signals: AssetSignals,
        resolved_context: ResolvedObservationContext,
    ) -> ObservedAsset | None:
        fingerprint = _build_observed_fingerprint(payload, signals)
        existing = (
            await db.execute(
                select(ObservedAsset).where(
                    ObservedAsset.environment == payload.environment,
                    ObservedAsset.fingerprint_key == fingerprint.key,
                )
            )
        ).scalar_one_or_none()

        source_types = [payload.source_type]
        observed_at = _coerce_utc(payload.observed_at) or _utc_now()
        if existing:
            existing.tenant = payload.tenant or existing.tenant
            existing.primary_ip = signals.primary_ip or existing.primary_ip
            existing.secondary_ip = signals.secondary_ip or existing.secondary_ip
            existing.mac_address = signals.mac_address or existing.mac_address
            existing.hostname = signals.hostname or existing.hostname
            existing.fqdn = signals.fqdn or existing.fqdn
            existing.site = resolved_context.site or existing.site
            existing.segment = resolved_context.segment or existing.segment
            existing.classification_basis = resolved_context.classification_basis or existing.classification_basis
            current_last_seen = _coerce_utc(existing.last_seen)
            if current_last_seen is None or observed_at > current_last_seen:
                existing.last_seen = observed_at
            existing.signals_seen = int(existing.signals_seen or 0) + 1
            current_sources = existing.source_types if isinstance(existing.source_types, list) else []
            existing.source_types = sorted({str(src) for src in [*current_sources, *source_types] if src})
            existing.metadata_json = {
                "source_system": payload.source_system,
                "sensor_id": payload.sensor_id,
                "collector_id": payload.collector_id,
            }
            return existing

        model = ObservedAsset(
            environment=payload.environment,
            tenant=payload.tenant,
            fingerprint_key=fingerprint.key,
            fingerprint_type=fingerprint.fingerprint_type,
            primary_ip=signals.primary_ip,
            secondary_ip=signals.secondary_ip,
            mac_address=signals.mac_address,
            hostname=signals.hostname,
            fqdn=signals.fqdn,
            site=resolved_context.site,
            segment=resolved_context.segment,
            classification_basis=resolved_context.classification_basis,
            first_seen=observed_at,
            last_seen=observed_at,
            signals_seen=1,
            source_types=source_types,
            metadata_json={
                "source_system": payload.source_system,
                "sensor_id": payload.sensor_id,
                "collector_id": payload.collector_id,
            },
        )
        db.add(model)
        await db.flush()
        return model

    @classmethod
    async def _upsert_observed_asset_link(
        cls,
        db: AsyncSession,
        *,
        observed_asset_id: int,
        asset_id: int,
        match_type: str,
        confidence: int,
        observed_at: datetime,
        payload: ObservationInput,
    ) -> None:
        with db.no_autoflush:
            link = (
                await db.execute(
                    select(ObservedAssetLink).where(
                        ObservedAssetLink.observed_asset_id == observed_asset_id,
                        ObservedAssetLink.asset_id == asset_id,
                    )
                )
            ).scalar_one_or_none()
        observed_at_utc = _coerce_utc(observed_at) or _utc_now()
        normalized_match = _normalize_text(match_type) or "heuristic"
        if link:
            link.last_seen = observed_at_utc
            link.confidence_score = max(int(link.confidence_score or 0), int(confidence or 0))
            link.match_type = normalized_match
            link.is_active = True
            link.metadata_json = {
                "source_type": payload.source_type,
                "source_system": payload.source_system,
            }
            return

        db.add(
            ObservedAssetLink(
                observed_asset_id=observed_asset_id,
                asset_id=asset_id,
                match_type=normalized_match,
                confidence_score=max(0, int(confidence or 0)),
                is_primary=True,
                is_active=True,
                first_seen=observed_at_utc,
                last_seen=observed_at_utc,
                metadata_json={
                    "source_type": payload.source_type,
                    "source_system": payload.source_system,
                },
            )
        )

    @classmethod
    def _build_observation(
        cls,
        payload: ObservationInput,
        record_uid: str,
        signals: AssetSignals,
        match: MatchResult,
        resolved_context: ResolvedObservationContext,
    ) -> AssetObservation:
        common = {
            "asset_id": match.asset.id if match.asset else None,
            "source_type": payload.source_type,
            "source_system": payload.source_system,
            "source_record_uid": record_uid,
            "environment": payload.environment,
            "tenant": payload.tenant,
            "site": resolved_context.site,
            "segment": resolved_context.segment,
            "classification_basis": resolved_context.classification_basis,
            "context_rule_id": resolved_context.context_rule_id,
            "observed_at": payload.observed_at,
            "collector_id": payload.collector_id,
            "sensor_id": payload.sensor_id,
            "mac_address": signals.mac_address,
            "hostname": signals.hostname,
            "fqdn": signals.fqdn,
            "asset_hint": signals.asset_hint,
            "identity_hint": getattr(payload, "identity_hint", None),
            "match_status": match.status,
            "match_confidence": match.confidence,
            "match_reason": match.reason,
            "raw_ref": payload.raw_ref,
        }

        if isinstance(payload, FlowObservationIn):
            return AssetObservation(
                **common,
                src_ip=_normalize_ip(payload.src_ip),
                dst_ip=_normalize_ip(payload.dst_ip),
                src_port=payload.src_port,
                dst_port=payload.dst_port,
                protocol=_normalize_lower(payload.protocol),
                transport=_normalize_lower(payload.transport),
                action=_normalize_lower(payload.action),
                vlan=_normalize_text(payload.vlan),
            )

        if isinstance(payload, DhcpLeaseObservationIn):
            return AssetObservation(
                **common,
                src_ip=_normalize_ip(payload.server_ip or payload.relay_ip),
                dst_ip=_normalize_ip(payload.ip),
                protocol="dhcp",
                action=_normalize_lower(payload.lease_state),
                vlan=None,
            )

        if isinstance(payload, AuthObservationIn):
            return AssetObservation(
                **common,
                src_ip=_normalize_ip(payload.ip_address),
                protocol="auth",
                action=_normalize_lower(payload.auth_event_type),
                vlan=None,
            )

        return AssetObservation(
            **common,
            src_ip=_normalize_ip(payload.client_ip),
            dst_ip=_normalize_ip(payload.response_ips[0]) if payload.response_ips else None,
            protocol="dns",
            action=_normalize_lower(payload.response_code),
            vlan=None,
        )

    @classmethod
    def _signals_from_observation(cls, observation: AssetObservation) -> AssetSignals:
        source_type = _normalize_lower(observation.source_type) or ""
        src_ip = _normalize_ip(observation.src_ip)
        dst_ip = _normalize_ip(observation.dst_ip)

        primary_ip: str | None = None
        secondary_ip: str | None = None
        if source_type == "dhcp":
            primary_ip = dst_ip or src_ip
            secondary_ip = src_ip
        elif source_type == "dns":
            primary_ip = src_ip
            secondary_ip = dst_ip
        else:
            if _is_private_ip(src_ip) and not _is_private_ip(dst_ip):
                primary_ip = src_ip
                secondary_ip = dst_ip
            elif _is_private_ip(dst_ip) and not _is_private_ip(src_ip):
                primary_ip = dst_ip
                secondary_ip = src_ip
            elif _is_private_ip(src_ip):
                primary_ip = src_ip
                secondary_ip = dst_ip
            else:
                primary_ip = src_ip or dst_ip
                secondary_ip = dst_ip if primary_ip == src_ip else src_ip

        return AssetSignals(
            primary_ip=primary_ip,
            secondary_ip=secondary_ip,
            mac_address=_normalize_mac(observation.mac_address),
            hostname=_normalize_lower(observation.hostname),
            fqdn=_normalize_lower(observation.fqdn),
            asset_hint=_normalize_lower(observation.asset_hint),
            source=source_type or "unknown",
        )

    @classmethod
    def _enrich_asset_from_observation(
        cls,
        asset: Asset,
        observation: AssetObservation,
        signals: AssetSignals,
    ) -> None:
        if signals.primary_ip and not asset.ip:
            asset.ip = signals.primary_ip
        if signals.mac_address and not asset.mac_address:
            asset.mac_address = signals.mac_address
        hostname = signals.hostname or signals.asset_hint
        if hostname and not asset.hostname:
            asset.hostname = hostname
        if hostname and not asset.name:
            asset.name = hostname
        if not asset.discovery_method:
            asset.discovery_method = f"observation_{observation.source_type}"
        if not asset.source and observation.source_system:
            asset.source = observation.source_system
        if not asset.tenant and observation.tenant:
            asset.tenant = observation.tenant
        current_last_seen = _coerce_utc(asset.last_seen)
        observed_at = _coerce_utc(observation.observed_at)
        if current_last_seen is None or (observed_at is not None and observed_at > current_last_seen):
            asset.last_seen = observed_at

    @classmethod
    async def reconcile_unlinked_observations(
        cls,
        db: AsyncSession,
        *,
        environment: str = "prod",
        limit: int = 1000,
    ) -> dict[str, int]:
        query = (
            select(AssetObservation)
            .where(
                AssetObservation.asset_id.is_(None),
                AssetObservation.match_status.in_(["ambiguous", "unresolved", "pending"]),
            )
            .order_by(AssetObservation.observed_at.desc(), AssetObservation.id.desc())
            .limit(max(1, int(limit)))
        )
        if environment in {"prod", "lab"}:
            query = query.where(AssetObservation.environment == environment)

        rows = (await db.execute(query)).scalars().all()
        relinked = 0
        still_ambiguous = 0
        unresolved = 0
        errors = 0

        for observation in rows:
            try:
                signals = cls._signals_from_observation(observation)
                match = await cls._resolve_asset(
                    db,
                    signals,
                    tenant=observation.tenant,
                )
                if match.asset is None:
                    if match.status == "ambiguous":
                        still_ambiguous += 1
                    else:
                        unresolved += 1
                    continue

                observation.asset_id = int(match.asset.id)
                observation.match_status = match.status
                observation.match_confidence = int(match.confidence or 0)
                observation.match_reason = f"reconciled:{match.reason}"
                cls._enrich_asset_from_observation(match.asset, observation, signals)
                relinked += 1
            except Exception:
                logger.exception(
                    "reconcile_unlinked_observation_failed observation_id=%s source_type=%s",
                    observation.id,
                    observation.source_type,
                )
                errors += 1

        return {
            "processed": len(rows),
            "relinked": relinked,
            "still_ambiguous": still_ambiguous,
            "unresolved": unresolved,
            "errors": errors,
        }
