from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from ipaddress import ip_address
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.telemetry import TelemetryPipelineState, TelemetrySourceHeartbeat
from app.schemas.observation import DhcpLeaseObservationIn, DnsObservationIn, FlowObservationIn
from app.services.observation_context_service import ObservationContextService
from app.services.observation_ingest_service import ObservationIngestService

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _to_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _parse_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return _to_utc(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            if text.endswith("Z"):
                text = text.replace("Z", "+00:00")
            return _to_utc(datetime.fromisoformat(text))
        except Exception:
            return None
    if isinstance(value, (int, float)):
        if value > 1_000_000_000_000:
            return datetime.fromtimestamp(value / 1000.0, tz=timezone.utc)
        return datetime.fromtimestamp(value, tz=timezone.utc)
    return None


def _to_int(value: Any) -> int | None:
    if value in {None, ""}:
        return None
    try:
        return int(value)
    except Exception:
        return None


def _restore_search_after_value(value: Any) -> Any:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        try:
            return float(text)
        except ValueError:
            return text


def _to_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _first_scalar(value: Any) -> str | None:
    if isinstance(value, list):
        for item in value:
            scalar = _first_scalar(item)
            if scalar:
                return scalar
        return None
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _get_nested(data: dict[str, Any], *paths: str) -> Any:
    for path in paths:
        current: Any = data
        valid = True
        for key in path.split("."):
            if isinstance(current, dict) and key in current:
                current = current[key]
            else:
                valid = False
                break
        if valid:
            return current
    return None


def _normalize_environment(value: Any) -> str:
    raw = str(value or "").strip().lower()
    if raw in {"prod", "production"}:
        return "prod"
    if raw in {"lab", "test", "testing", "staging", "dev", "development"}:
        return "lab"
    return "prod"


def _heartbeat_environment_expr():
    return func.coalesce(TelemetrySourceHeartbeat.metadata_json["environment"].astext, "prod")


def _context_candidate_ips_from_payload(
    payload: FlowObservationIn | DhcpLeaseObservationIn | DnsObservationIn,
) -> list[str]:
    candidates: list[str] = []

    if isinstance(payload, FlowObservationIn):
        raw_values = [payload.src_ip, payload.dst_ip]
    elif isinstance(payload, DhcpLeaseObservationIn):
        raw_values = [payload.ip, payload.server_ip, payload.relay_ip]
    else:
        raw_values = [payload.client_ip, *(payload.response_ips or [])]

    for value in raw_values:
        if not value:
            continue
        try:
            candidates.append(str(ip_address(str(value).strip())))
        except ValueError:
            continue

    deduped: list[str] = []
    seen: set[str] = set()
    for value in candidates:
        if value in seen:
            continue
        seen.add(value)
        deduped.append(value)
    return deduped


class ObservationOpenSearchClient:
    def __init__(self) -> None:
        self.base_url = settings.OPENSEARCH_URL.rstrip("/")
        self.verify = bool(settings.OPENSEARCH_VERIFY_TLS)
        self.auth = None
        if settings.OPENSEARCH_USERNAME and settings.OPENSEARCH_PASSWORD:
            self.auth = (settings.OPENSEARCH_USERNAME, settings.OPENSEARCH_PASSWORD)

    async def ping(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=5.0, verify=self.verify, auth=self.auth) as client:
                response = await client.get(f"{self.base_url}")
                return response.status_code < 500
        except Exception:
            return False

    async def search(
        self,
        index_pattern: str,
        source_type: str,
        since: datetime,
        size: int,
        search_after: list[Any] | None = None,
    ) -> list[dict[str, Any]]:
        since_iso = since.isoformat()
        should_filters: list[dict[str, Any]] = []
        min_should_match = 0

        if source_type == "flow":
            should_filters = [
                {"match_phrase": {"source_type": "flow"}},
                {"exists": {"field": "source.ip"}},
                {"exists": {"field": "src_ip"}},
            ]
            min_should_match = 1
        elif source_type == "dhcp":
            should_filters = [
                {"match_phrase": {"source_type": "dhcp"}},
                {"exists": {"field": "dhcp.client.ip"}},
                {"exists": {"field": "client.ip"}},
                {"exists": {"field": "lease.ip"}},
            ]
            min_should_match = 1
        elif source_type == "dns":
            should_filters = [
                {"match_phrase": {"source_type": "dns"}},
                {"exists": {"field": "dns.question.name"}},
                {"exists": {"field": "query_name"}},
            ]
            min_should_match = 1

        query: dict[str, Any] = {
            "size": size,
            "sort": [
                {"@timestamp": {"order": "asc", "unmapped_type": "date"}},
                {"_id": {"order": "asc"}},
            ],
            "query": {
                "bool": {
                    "must": [
                        {
                            "bool": {
                                "should": [
                                    {"range": {"@timestamp": {"gte": since_iso}}},
                                    {"range": {"ingested_at": {"gte": since_iso}}},
                                    {"range": {"timestamp": {"gte": since_iso}}},
                                ],
                                "minimum_should_match": 1,
                            }
                        },
                    ]
                }
            },
        }
        if should_filters:
            query["query"]["bool"]["should"] = should_filters
            query["query"]["bool"]["minimum_should_match"] = min_should_match
        if search_after:
            query["search_after"] = search_after

        async with httpx.AsyncClient(timeout=20.0, verify=self.verify, auth=self.auth) as client:
            response = await client.post(
                f"{self.base_url}/{index_pattern}/_search",
                params={
                    "ignore_unavailable": "true",
                    "allow_no_indices": "true",
                    "expand_wildcards": "open",
                },
                json=query,
            )
            response.raise_for_status()
            payload = response.json()
            return payload.get("hits", {}).get("hits", [])


class ObservationNormalizer:
    @staticmethod
    def flow(hit: dict[str, Any]) -> FlowObservationIn | None:
        doc = hit.get("_source") or {}
        source_record_uid = str(_get_nested(doc, "source_record_uid") or hit.get("_id") or "")
        observed_at = _parse_datetime(_get_nested(doc, "@timestamp", "timestamp")) or _utc_now()
        src_ip = _first_scalar(_get_nested(doc, "source.ip", "src_ip", "client.ip"))
        dst_ip = _first_scalar(_get_nested(doc, "destination.ip", "dst_ip", "server.ip"))
        if not src_ip or not dst_ip:
            return None

        hostname = _first_scalar(_get_nested(doc, "host.name", "host.hostname", "hostname"))
        return FlowObservationIn(
            source_system=str(_get_nested(doc, "source_system", "observer.name") or hit.get("_index") or "opensearch-flow"),
            source_record_uid=source_record_uid,
            environment=_normalize_environment(_get_nested(doc, "environment", "labels.environment")),
            tenant=_first_scalar(_get_nested(doc, "tenant", "labels.tenant")),
            site=_first_scalar(_get_nested(doc, "site", "labels.site")),
            segment=_first_scalar(_get_nested(doc, "segment", "labels.segment")),
            observed_at=observed_at,
            collector_id=_first_scalar(_get_nested(doc, "collector_id", "observer.hostname")),
            sensor_id=_first_scalar(_get_nested(doc, "sensor_id", "observer.name", "agent.id")),
            src_ip=src_ip,
            dst_ip=dst_ip,
            src_port=_to_int(_get_nested(doc, "source.port", "src_port")),
            dst_port=_to_int(_get_nested(doc, "destination.port", "dst_port")),
            protocol=_first_scalar(_get_nested(doc, "network.transport", "network.protocol", "protocol")),
            transport=_first_scalar(_get_nested(doc, "transport", "network.type")),
            action=_first_scalar(_get_nested(doc, "event.action", "action")),
            bytes_in=_to_int(_get_nested(doc, "destination.bytes", "bytes_in")),
            bytes_out=_to_int(_get_nested(doc, "source.bytes", "bytes_out")),
            asset_hint=_first_scalar(_get_nested(doc, "asset_key")),
            identity_hint=_first_scalar(_get_nested(doc, "identity_key", "user.name")),
            hostname=hostname,
            fqdn=_first_scalar(_get_nested(doc, "fqdn", "host.domain")),
            mac_address=_first_scalar(_get_nested(doc, "host.mac", "source.mac", "mac_address")),
            vlan=_first_scalar(_get_nested(doc, "vlan", "network.vlan.id")),
            raw_ref={
                "index": hit.get("_index"),
                "document_id": hit.get("_id"),
                "source_record_uid": source_record_uid,
            },
        )

    @staticmethod
    def dhcp(hit: dict[str, Any]) -> DhcpLeaseObservationIn | None:
        doc = hit.get("_source") or {}
        source_record_uid = str(_get_nested(doc, "source_record_uid") or hit.get("_id") or "")
        observed_at = _parse_datetime(_get_nested(doc, "@timestamp", "timestamp")) or _utc_now()
        lease_ip = _first_scalar(_get_nested(doc, "dhcp.client.ip", "client.ip", "lease.ip", "ip"))
        mac = _first_scalar(_get_nested(doc, "dhcp.client.mac", "client.mac", "host.mac", "mac_address"))
        if not lease_ip or not mac:
            return None

        return DhcpLeaseObservationIn(
            source_system=str(_get_nested(doc, "source_system", "observer.name") or hit.get("_index") or "opensearch-dhcp"),
            source_record_uid=source_record_uid,
            environment=_normalize_environment(_get_nested(doc, "environment", "labels.environment")),
            tenant=_first_scalar(_get_nested(doc, "tenant", "labels.tenant")),
            site=_first_scalar(_get_nested(doc, "site", "labels.site")),
            segment=_first_scalar(_get_nested(doc, "segment", "labels.segment")),
            observed_at=observed_at,
            collector_id=_first_scalar(_get_nested(doc, "collector_id", "observer.hostname")),
            sensor_id=_first_scalar(_get_nested(doc, "sensor_id", "observer.name")),
            server_ip=_first_scalar(_get_nested(doc, "server.ip", "dhcp.server.ip")),
            relay_ip=_first_scalar(_get_nested(doc, "relay.ip", "dhcp.relay.ip")),
            ip=lease_ip,
            mac_address=mac,
            hostname=_first_scalar(_get_nested(doc, "host.name", "dhcp.hostname", "hostname")),
            fqdn=_first_scalar(_get_nested(doc, "fqdn")),
            dhcp_client_id=_first_scalar(_get_nested(doc, "dhcp.client_id", "dhcp.client.id")),
            vendor_class=_first_scalar(_get_nested(doc, "dhcp.vendor_class", "dhcp.option.vendor_class_identifier")),
            lease_state=_first_scalar(_get_nested(doc, "lease_state", "event.action", "dhcp.lease_state")),
            lease_start_at=_parse_datetime(_get_nested(doc, "lease.start", "dhcp.lease.start")),
            lease_end_at=_parse_datetime(_get_nested(doc, "lease.end", "dhcp.lease.end")),
            asset_hint=_first_scalar(_get_nested(doc, "asset_key")),
            raw_ref={
                "index": hit.get("_index"),
                "document_id": hit.get("_id"),
                "source_record_uid": source_record_uid,
            },
        )

    @staticmethod
    def dns(hit: dict[str, Any]) -> DnsObservationIn | None:
        doc = hit.get("_source") or {}
        source_record_uid = str(_get_nested(doc, "source_record_uid") or hit.get("_id") or "")
        observed_at = _parse_datetime(_get_nested(doc, "@timestamp", "timestamp")) or _utc_now()
        query_name = _first_scalar(_get_nested(doc, "dns.question.name", "query_name"))
        record_type = _first_scalar(_get_nested(doc, "dns.question.type", "record_type"))
        if not query_name or not record_type:
            return None

        response_ips: list[str] = []
        for answer in _to_list(_get_nested(doc, "dns.answers")):
            if isinstance(answer, dict):
                value = _first_scalar(answer.get("data"))
                if value:
                    response_ips.append(value)
        for value in _to_list(_get_nested(doc, "response_ips")):
            scalar = _first_scalar(value)
            if scalar:
                response_ips.append(scalar)

        canonical_name = None
        for answer in _to_list(_get_nested(doc, "dns.answers")):
            if isinstance(answer, dict) and str(answer.get("type") or "").upper() == "CNAME":
                canonical_name = _first_scalar(answer.get("data"))
                break

        return DnsObservationIn(
            source_system=str(_get_nested(doc, "source_system", "observer.name") or hit.get("_index") or "opensearch-dns"),
            source_record_uid=source_record_uid,
            environment=_normalize_environment(_get_nested(doc, "environment", "labels.environment")),
            tenant=_first_scalar(_get_nested(doc, "tenant", "labels.tenant")),
            site=_first_scalar(_get_nested(doc, "site", "labels.site")),
            segment=_first_scalar(_get_nested(doc, "segment", "labels.segment")),
            observed_at=observed_at,
            collector_id=_first_scalar(_get_nested(doc, "collector_id", "observer.hostname")),
            sensor_id=_first_scalar(_get_nested(doc, "sensor_id", "observer.name")),
            client_ip=_first_scalar(_get_nested(doc, "source.ip", "client_ip")),
            query_name=query_name,
            record_type=record_type,
            response_ips=response_ips,
            canonical_name=canonical_name,
            response_code=_first_scalar(_get_nested(doc, "dns.response_code", "response_code")),
            ttl_seconds=_to_int(_get_nested(doc, "dns.answers.0.ttl", "ttl_seconds")),
            asset_hint=_first_scalar(_get_nested(doc, "asset_key")),
            hostname=_first_scalar(_get_nested(doc, "host.name", "hostname")),
            fqdn=_first_scalar(_get_nested(doc, "fqdn")),
            raw_ref={
                "index": hit.get("_index"),
                "document_id": hit.get("_id"),
                "source_record_uid": source_record_uid,
            },
        )


class ObservationCollectionService:
    PIPELINES = (
        ("obs_flow", "flow", "OBSERVATION_INDEX_FLOW"),
        ("obs_dhcp", "dhcp", "OBSERVATION_INDEX_DHCP"),
        ("obs_dns", "dns", "OBSERVATION_INDEX_DNS"),
    )

    @staticmethod
    async def _get_or_create_state(
        db: AsyncSession,
        pipeline_name: str,
        source_type: str,
        index_pattern: str,
    ) -> TelemetryPipelineState:
        state = (
            await db.execute(
                select(TelemetryPipelineState).where(TelemetryPipelineState.pipeline_name == pipeline_name)
            )
        ).scalar_one_or_none()
        if state:
            return state
        state = TelemetryPipelineState(
            pipeline_name=pipeline_name,
            source_type=source_type,
            index_pattern=index_pattern,
            total_read=0,
            total_parsed=0,
            total_dropped=0,
            total_error=0,
            total_created=0,
            total_duplicates=0,
            last_batch_read=0,
            last_batch_parsed=0,
            last_batch_dropped=0,
            last_batch_error=0,
            last_batch_created=0,
            last_batch_duplicates=0,
        )
        db.add(state)
        await db.flush()
        return state

    @staticmethod
    async def _upsert_source_heartbeat(
        db: AsyncSession,
        *,
        source_type: str,
        environment: str,
        tenant: str | None,
        site: str | None,
        segment: str | None,
        collector_id: str | None,
        sensor_id: str | None,
        observed_at: datetime,
        classification_basis: str | None,
    ) -> None:
        now = _utc_now()
        tolerance = float(settings.TELEMETRY_CLOCK_SKEW_TOLERANCE_SECONDS)
        observed_at_utc = _to_utc(observed_at) or now
        skew_seconds = 0.0
        heartbeat_seen = observed_at_utc
        lag_raw = (now - observed_at_utc).total_seconds()
        if lag_raw < 0 and abs(lag_raw) > tolerance:
            skew_seconds = abs(lag_raw)
            heartbeat_seen = now

        hb_sensor = sensor_id or collector_id or f"{source_type}-unknown"
        environment_key = _normalize_environment(environment)
        rows = (
            await db.execute(
                select(TelemetrySourceHeartbeat)
                .where(
                    TelemetrySourceHeartbeat.source_type == source_type,
                    TelemetrySourceHeartbeat.sensor_id == hb_sensor,
                    _heartbeat_environment_expr() == environment_key,
                )
                .order_by(
                    TelemetrySourceHeartbeat.last_seen.desc().nullslast(),
                    TelemetrySourceHeartbeat.id.desc(),
                )
            )
        ).scalars().all()
        hb = rows[0] if rows else None

        if hb and len(rows) > 1:
            for duplicate in rows[1:]:
                hb.first_seen = min(
                    _to_utc(hb.first_seen) or heartbeat_seen,
                    _to_utc(duplicate.first_seen) or heartbeat_seen,
                )
                hb.last_seen = max(
                    _to_utc(hb.last_seen) or heartbeat_seen,
                    _to_utc(duplicate.last_seen) or heartbeat_seen,
                )
                hb.last_event_time = max(
                    _to_utc(hb.last_event_time) or observed_at_utc,
                    _to_utc(duplicate.last_event_time) or observed_at_utc,
                )
                hb.events_seen = int(hb.events_seen or 0) + int(duplicate.events_seen or 0)
                hb.tenant = hb.tenant or duplicate.tenant
                hb.site = hb.site or duplicate.site
                hb.segment = hb.segment or duplicate.segment
                hb.collector_id = hb.collector_id or duplicate.collector_id
                await db.delete(duplicate)

        if hb:
            hb.last_seen = heartbeat_seen
            hb.last_event_time = observed_at_utc
            hb.events_seen = int(hb.events_seen or 0) + 1
            hb.tenant = tenant or hb.tenant
            hb.site = site or hb.site
            hb.segment = segment or hb.segment
            hb.collector_id = collector_id or hb.collector_id
            hb.metadata_json = {
                "environment": environment,
                "classification_basis": classification_basis or "unknown",
                "clock_skew_correction_seconds": skew_seconds,
            }
            return

        db.add(
            TelemetrySourceHeartbeat(
                source_type=source_type,
                sensor_id=hb_sensor,
                tenant=tenant,
                site=site,
                segment=segment,
                collector_id=collector_id,
                first_seen=heartbeat_seen,
                last_seen=heartbeat_seen,
                last_event_time=observed_at_utc,
                events_seen=1,
                metadata_json={
                    "environment": environment,
                    "classification_basis": classification_basis or "unknown",
                    "clock_skew_correction_seconds": skew_seconds,
                },
            )
        )

    @staticmethod
    def _normalize_hit(hit: dict[str, Any], source_type: str) -> FlowObservationIn | DhcpLeaseObservationIn | DnsObservationIn | None:
        if source_type == "flow":
            return ObservationNormalizer.flow(hit)
        if source_type == "dhcp":
            return ObservationNormalizer.dhcp(hit)
        if source_type == "dns":
            return ObservationNormalizer.dns(hit)
        return None

    @staticmethod
    async def run_once(db: AsyncSession) -> dict[str, Any]:
        if not settings.OBSERVATION_INGEST_ENABLED:
            return {"status": "disabled", "pipelines": []}

        client = ObservationOpenSearchClient()
        if not await client.ping():
            logger.warning("Observation ingest: OpenSearch unreachable at %s", settings.OPENSEARCH_URL)
            return {"status": "opensearch_unreachable", "pipelines": []}

        now = _utc_now()
        batch_size = int(settings.OBSERVATION_INGEST_BATCH_SIZE)
        lookback = timedelta(minutes=int(settings.OBSERVATION_INGEST_LOOKBACK_MINUTES))
        overlap = timedelta(seconds=max(0, int(settings.OBSERVATION_INGEST_OVERLAP_SECONDS)))
        summary: list[dict[str, Any]] = []
        reconcile_summary: dict[str, Any] = {
            "processed": 0,
            "relinked": 0,
            "still_ambiguous": 0,
            "unresolved": 0,
            "errors": 0,
            "enabled": bool(settings.OBSERVATION_RECONCILE_ENABLED),
        }
        rules_cache: dict[str, list[Any]] = {}

        for pipeline_name, source_type, index_config_key in ObservationCollectionService.PIPELINES:
            index_pattern = str(getattr(settings, index_config_key))
            state = await ObservationCollectionService._get_or_create_state(
                db, pipeline_name, source_type, index_pattern
            )

            read = 0
            parsed = 0
            dropped = 0
            errors = 0
            created = 0
            duplicates = 0
            matched = 0
            ambiguous = 0
            unresolved = 0
            created_assets = 0
            last_error = None

            last_cursor_at = _to_utc(state.last_cursor_at) or (now - lookback)
            query_since = max(last_cursor_at - overlap, now - lookback)
            search_after = None
            restored_sort_value = _restore_search_after_value(state.last_sort_value)
            if restored_sort_value is not None and state.last_doc_id:
                search_after = [restored_sort_value, state.last_doc_id]

            try:
                hits = await client.search(index_pattern, source_type, query_since, batch_size, search_after)
                read = len(hits)
                payloads: list[FlowObservationIn | DhcpLeaseObservationIn | DnsObservationIn] = []
                for hit in hits:
                    normalized = ObservationCollectionService._normalize_hit(hit, source_type)
                    if normalized is None:
                        dropped += 1
                        continue
                    resolved_context = await ObservationContextService.resolve_context(
                        db,
                        environment=normalized.environment,
                        tenant=normalized.tenant,
                        payload_site=normalized.site,
                        payload_segment=normalized.segment,
                        sensor_id=normalized.sensor_id,
                        source_system=normalized.source_system,
                        candidate_ips=_context_candidate_ips_from_payload(normalized),
                        rules_cache=rules_cache,
                    )
                    if not normalized.site and resolved_context.site:
                        normalized.site = resolved_context.site
                    if not normalized.segment and resolved_context.segment:
                        normalized.segment = resolved_context.segment
                    payloads.append(normalized)
                    parsed += 1
                    await ObservationCollectionService._upsert_source_heartbeat(
                        db,
                        source_type=source_type,
                        environment=normalized.environment,
                        tenant=normalized.tenant,
                        site=normalized.site,
                        segment=normalized.segment,
                        collector_id=normalized.collector_id,
                        sensor_id=normalized.sensor_id,
                        observed_at=normalized.observed_at,
                        classification_basis=resolved_context.classification_basis,
                    )

                if source_type == "flow":
                    batch_result = await ObservationIngestService.ingest_flow_batch(db, payloads)  # type: ignore[arg-type]
                elif source_type == "dhcp":
                    batch_result = await ObservationIngestService.ingest_dhcp_batch(db, payloads)  # type: ignore[arg-type]
                else:
                    batch_result = await ObservationIngestService.ingest_dns_batch(db, payloads)  # type: ignore[arg-type]

                created = batch_result.created
                duplicates = batch_result.duplicates
                matched = batch_result.matched
                ambiguous = batch_result.ambiguous
                unresolved = batch_result.unresolved
                created_assets = batch_result.created_assets
                errors += batch_result.errors

                if hits:
                    last_hit = hits[-1]
                    sort_values = last_hit.get("sort") or []
                    state.last_doc_id = str(last_hit.get("_id") or state.last_doc_id or "")
                    if sort_values:
                        state.last_sort_value = str(sort_values[0])
                    last_ts = _parse_datetime(
                        _get_nested(last_hit.get("_source") or {}, "@timestamp", "ingested_at", "timestamp")
                    )
                    state.last_cursor_at = max(last_cursor_at, last_ts) if last_ts is not None else last_cursor_at
                else:
                    state.last_cursor_at = last_cursor_at

                latest_known_doc = max(
                    [
                        candidate
                        for candidate in (
                            _parse_datetime(
                                (state.metadata_json or {}).get("last_new_doc_at")
                                if isinstance(state.metadata_json, dict)
                                else None
                            ),
                            _to_utc(state.last_cursor_at),
                        )
                        if candidate is not None
                    ],
                    default=now,
                )
                existing_metadata = state.metadata_json if isinstance(state.metadata_json, dict) else {}
                state.metadata_json = {
                    **existing_metadata,
                    "last_new_doc_at": latest_known_doc.isoformat(),
                }

                if errors == 0:
                    state.last_success_at = now

            except Exception as exc:
                logger.exception("Observation ingest pipeline failed: %s", pipeline_name)
                errors += 1
                last_error = str(exc)

            state.total_read = int(state.total_read or 0) + read
            state.total_parsed = int(state.total_parsed or 0) + parsed
            state.total_dropped = int(state.total_dropped or 0) + dropped
            state.total_error = int(state.total_error or 0) + errors
            state.total_created = int(state.total_created or 0) + created
            state.total_duplicates = int(state.total_duplicates or 0) + duplicates
            state.last_batch_read = read
            state.last_batch_parsed = parsed
            state.last_batch_dropped = dropped
            state.last_batch_error = errors
            state.last_batch_created = created
            state.last_batch_duplicates = duplicates
            state.last_error = last_error
            state.last_ingest_at = now
            state.lag_seconds = max(0.0, (now - _to_utc(state.last_cursor_at)).total_seconds()) if state.last_cursor_at else None

            summary.append(
                {
                    "pipeline_name": pipeline_name,
                    "source_type": source_type,
                    "index_pattern": index_pattern,
                    "read": read,
                    "parsed": parsed,
                    "dropped": dropped,
                    "error": errors,
                    "created_observations": created,
                    "duplicates": duplicates,
                    "matched": matched,
                    "ambiguous": ambiguous,
                    "unresolved": unresolved,
                    "created_assets": created_assets,
                    "last_cursor_at": state.last_cursor_at.isoformat() if state.last_cursor_at else None,
                    "lag_seconds": state.lag_seconds,
                    "last_success_at": state.last_success_at.isoformat() if state.last_success_at else None,
                    "last_error": last_error,
                }
            )

        if settings.OBSERVATION_RECONCILE_ENABLED:
            try:
                reconcile_summary = await ObservationIngestService.reconcile_unlinked_observations(
                    db,
                    environment="all",
                    limit=int(settings.OBSERVATION_RECONCILE_LIMIT),
                )
                reconcile_summary["enabled"] = True
            except Exception:
                logger.exception("Observation reconcile failed after ingest cycle")
                reconcile_summary = {
                    "processed": 0,
                    "relinked": 0,
                    "still_ambiguous": 0,
                    "unresolved": 0,
                    "errors": 1,
                    "enabled": True,
                }

        await db.commit()
        return {
            "status": "ok",
            "pipelines": summary,
            "reconcile": reconcile_summary,
            "generated_at": now.isoformat(),
        }
