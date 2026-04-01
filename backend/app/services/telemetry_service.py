from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from ipaddress import ip_address
from typing import Any

import httpx
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.asset import Asset
from app.models.correlation import ObservedSession
from app.models.identity import Identity
from app.models.observation import AssetObservation, ObservedAsset, ObservedAssetLink
from app.models.security import Alert, Event
from app.models.telemetry import TelemetryPipelineState, TelemetrySourceHeartbeat
from app.services.asset_match_service import AssetMatchService, AssetMatchSignals
from app.services.asset_online_status_service import AssetOnlineStatusService
from app.services.observation_context_service import ObservationContextService
from app.services.product_scope_service import ProductScopeService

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
    if isinstance(value, (int, float)):
        if value > 1_000_000_000_000:
            return datetime.fromtimestamp(value / 1000.0, tz=timezone.utc)
        return datetime.fromtimestamp(value, tz=timezone.utc)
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
    return None


def _to_int(value: Any) -> int | None:
    if value is None or value == "":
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


def _normalize_environment(value: Any, *, fallback_text: str | None = None) -> str:
    raw = str(value or "").strip().lower()
    if raw in {"prod", "production"}:
        return "prod"
    if raw in {"lab", "test", "testing", "staging", "dev", "development"}:
        return "lab"
    text = str(fallback_text or "").strip().lower()
    if any(marker in text for marker in (" test", "teste", "lab", "staging", "dev ")):
        return "lab"
    return "prod"


def _heartbeat_environment_expr():
    return func.coalesce(TelemetrySourceHeartbeat.metadata_json["environment"].astext, "prod")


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


@dataclass
class TelemetryEventNormalized:
    event_id: str
    event_time: datetime
    source_type: str
    environment: str
    event_type: str
    severity: str
    tenant: str | None
    site: str | None
    segment: str | None
    asset_key: str | None
    identity_key: str | None
    src_ip: str | None
    dst_ip: str | None
    src_port: int | None
    dst_port: int | None
    protocol: str | None
    action: str | None
    bytes_in: int | None
    bytes_out: int | None
    sensor_id: str | None
    collector_id: str | None
    raw_ref: dict[str, Any]
    details: str | None = None


class OpenSearchTelemetryClient:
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
        must: list[dict[str, Any]] = [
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
        should_filters: list[dict[str, Any]] = []
        min_should_match = 0

        if source_type == "zeek":
            should_filters = [
                {"match_phrase": {"event.module": "zeek"}},
                {"match_phrase": {"source_type": "zeek"}},
            ]
            min_should_match = 1
        elif source_type == "suricata":
            should_filters = [
                {"match_phrase": {"event.module": "suricata"}},
                {"match_phrase": {"source_type": "suricata"}},
            ]
            min_should_match = 1
        elif source_type == "flow":
            should_filters = [
                {"match_phrase": {"source_type": "flow"}},
                {"exists": {"field": "source.ip"}},
                {"exists": {"field": "src_ip"}},
            ]
            min_should_match = 1
        elif source_type == "endpoint":
            should_filters = [
                {"match_phrase": {"source_type": "endpoint"}},
                {"exists": {"field": "host.name"}},
                {"exists": {"field": "agent.id"}},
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
                    "must": must,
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


class TelemetryNormalizer:
    @staticmethod
    def _infer_event_type(source_type: str, doc: dict[str, Any], action: str | None) -> tuple[str, str]:
        event_code = str(_get_nested(doc, "event.code", "winlog.event_id", "event_id") or "").strip()
        action_text = (action or "").lower()

        if source_type == "endpoint":
            if event_code == "4625" or "failed_logon" in action_text:
                return "failed_logon", "medium"
            if event_code == "4624" or "logon_success" in action_text:
                return "logon_success", "info"
            if event_code == "4740" or "account_lockout" in action_text:
                return "account_lockout", "high"
            if "heartbeat" in action_text:
                return "endpoint_heartbeat", "info"
            return "endpoint_activity", "info"

        if source_type == "suricata":
            severity = _to_int(_get_nested(doc, "alert.severity", "suricata.eve.alert.severity")) or 3
            if severity <= 1:
                return "ioc_communication", "high"
            if severity == 2:
                return "ioc_communication", "medium"
            return "nsm_alert", "medium"

        if source_type == "zeek":
            return "protocol_observation", "info"
        return "flow_observation", "info"

    @staticmethod
    def normalize_hit(hit: dict[str, Any], source_type: str) -> TelemetryEventNormalized | None:
        doc = hit.get("_source") or {}
        event_id = str(_get_nested(doc, "source_record_uid") or hit.get("_id") or "").strip()
        if not event_id:
            return None

        event_time = _parse_datetime(
            _get_nested(doc, "@timestamp", "event.created", "event.ingested", "timestamp")
        ) or _utc_now()

        src_ip = _get_nested(doc, "source.ip", "src_ip", "id.orig_h", "net.src.ip")
        dst_ip = _get_nested(doc, "destination.ip", "dst_ip", "id.resp_h", "net.dst.ip")
        src_port = _to_int(_get_nested(doc, "source.port", "src_port", "id.orig_p"))
        dst_port = _to_int(_get_nested(doc, "destination.port", "dst_port", "id.resp_p"))

        protocol = _get_nested(doc, "network.transport", "network.protocol", "proto", "protocol")
        action = _get_nested(doc, "event.action", "action", "suricata.eve.event_type")

        bytes_out = _to_int(_get_nested(doc, "source.bytes", "bytes_out", "network.bytes_out"))
        bytes_in = _to_int(_get_nested(doc, "destination.bytes", "bytes_in", "network.bytes_in"))

        identity_key = (
            _get_nested(
                doc,
                "user.name",
                "identity_key",
                "subject.user",
                "subject_id",
                "winlog.event_data.TargetUserName",
                "winlog.event_data.SubjectUserName",
            )
            or None
        )
        if identity_key:
            identity_key = str(identity_key).strip().lower()

        asset_key = (
            _get_nested(doc, "host.name", "asset_key", "agent.name", "observer.hostname")
            or None
        )
        if asset_key:
            asset_key = str(asset_key).strip().lower()

        sensor_id = _get_nested(doc, "sensor.id", "observer.name", "agent.id", "sensor_id")
        collector_id = _get_nested(doc, "collector.id", "observer.hostname", "collector_id")
        tenant = _get_nested(doc, "tenant", "labels.tenant")
        site = _get_nested(doc, "site", "labels.site")
        segment = _get_nested(doc, "segment", "labels.segment")

        event_type, severity = TelemetryNormalizer._infer_event_type(source_type, doc, str(action or ""))
        details = (
            _get_nested(doc, "message", "alert.signature", "suricata.eve.alert.signature")
            or f"{source_type}:{event_type}"
        )
        environment = _normalize_environment(
            _get_nested(doc, "environment", "labels.environment", "labels.env"),
            fallback_text=str(details),
        )

        return TelemetryEventNormalized(
            event_id=event_id,
            event_time=event_time,
            source_type=source_type,
            environment=environment,
            event_type=event_type,
            severity=severity,
            tenant=str(tenant).strip().lower() if tenant else None,
            site=str(site).strip() if site else None,
            segment=str(segment).strip() if segment else None,
            asset_key=asset_key,
            identity_key=identity_key,
            src_ip=str(src_ip).strip() if src_ip else None,
            dst_ip=str(dst_ip).strip() if dst_ip else None,
            src_port=src_port,
            dst_port=dst_port,
            protocol=str(protocol).strip().lower() if protocol else None,
            action=str(action).strip().lower() if action else None,
            bytes_in=bytes_in,
            bytes_out=bytes_out,
            sensor_id=str(sensor_id).strip() if sensor_id else None,
            collector_id=str(collector_id).strip() if collector_id else None,
            raw_ref=doc,
            details=str(details)[:1500] if details else None,
        )


class TelemetryIngestService:
    PIPELINES = (
        ("flow", "flow", "TELEMETRY_INDEX_FLOW"),
        ("zeek", "zeek", "TELEMETRY_INDEX_NSM"),
        ("suricata", "suricata", "TELEMETRY_INDEX_NSM"),
        ("endpoint", "endpoint", "TELEMETRY_INDEX_ENDPOINT"),
    )

    @staticmethod
    def _pipeline_index(name: str) -> str:
        env_name = f"TELEMETRY_INDEX_{name.upper()}"
        if hasattr(settings, env_name):
            return str(getattr(settings, env_name))
        return str(getattr(settings, "TELEMETRY_INDEX_NSM"))

    @staticmethod
    def _pick_asset_ips(event: TelemetryEventNormalized) -> tuple[str | None, str | None]:
        candidates: list[str] = []
        for value in [event.src_ip, event.dst_ip]:
            if not value:
                continue
            try:
                candidates.append(str(ip_address(value)))
            except ValueError:
                continue

        private = [ip for ip in candidates if ip_address(ip).is_private]
        if private:
            secondary = next((ip for ip in candidates if ip != private[0]), None)
            return private[0], secondary
        if candidates:
            return candidates[0], candidates[1] if len(candidates) > 1 else None
        return None, None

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
            last_batch_created=0,
            last_batch_duplicates=0,
        )
        db.add(state)
        await db.flush()
        return state

    @staticmethod
    async def _resolve_asset_id(
        db: AsyncSession,
        event: TelemetryEventNormalized,
        cache: dict[str, int | None],
    ) -> int | None:
        primary_ip, secondary_ip = TelemetryIngestService._pick_asset_ips(event)
        cache_key = "|".join([event.asset_key or "", primary_ip or "", secondary_ip or ""])
        if cache_key in cache:
            return cache[cache_key]

        match = await AssetMatchService.resolve_asset(
            db,
            AssetMatchSignals(
                primary_ip=primary_ip,
                secondary_ip=secondary_ip,
                hostname=event.asset_key,
                asset_hint=event.asset_key,
                tenant=event.tenant,
                source=event.source_type,
            ),
        )
        asset_id = int(match.asset.id) if match.asset is not None and match.status == "matched" else None
        cache[cache_key] = asset_id
        return asset_id

    @staticmethod
    async def _resolve_identity_id(
        db: AsyncSession,
        event: TelemetryEventNormalized,
        cache: dict[str, int | None],
    ) -> int | None:
        if not event.identity_key:
            return None
        
        tenant_key = (event.tenant or "").strip().lower()
        cache_key = f"{tenant_key}|{event.identity_key}"
        if cache_key in cache:
            return cache[cache_key]

        from app.services.identity_service import IdentityService
        from app.schemas.user_identity import UserIdentitySignals
        
        identity = await IdentityService.handle_user_signal(
            db,
            UserIdentitySignals(
                username=event.identity_key,
                tenant=event.tenant,
                source=event.source_type,
            )
        )
        
        identity_id = int(identity.id) if identity else None
        cache[cache_key] = identity_id
        return identity_id

    @staticmethod
    async def _upsert_observed_session(
        db: AsyncSession,
        identity_id: int | None,
        asset_id: int | None,
        source_type: str,
        event_time: datetime,
        identity_key: str | None,
    ) -> None:
        if not identity_id or not asset_id:
            return
        discovery_method = f"telemetry_{source_type}"
        session = (
            await db.execute(
                select(ObservedSession).where(
                    ObservedSession.identity_id == identity_id,
                    ObservedSession.asset_id == asset_id,
                    ObservedSession.discovery_method == discovery_method,
                )
            )
        ).scalar_one_or_none()

        if session:
            session.last_seen = max(_to_utc(session.last_seen) or event_time, event_time)
            if not session.first_seen:
                session.first_seen = event_time
            if identity_key:
                session.session_metadata = str({"identity_key": identity_key, "source": source_type})
            return

        db.add(
            ObservedSession(
                identity_id=identity_id,
                asset_id=asset_id,
                discovery_method=discovery_method,
                first_seen=event_time,
                last_seen=event_time,
                session_metadata=str({"identity_key": identity_key, "source": source_type}),
            )
        )

    @staticmethod
    async def _upsert_source_heartbeat(
        db: AsyncSession,
        event: TelemetryEventNormalized,
        now: datetime,
    ) -> None:
        classification_basis = "payload" if (event.site or event.segment) else "unknown"
        tolerance = float(settings.TELEMETRY_CLOCK_SKEW_TOLERANCE_SECONDS)
        event_lag_raw = (now - event.event_time).total_seconds()
        skew_seconds = abs(event_lag_raw) if event_lag_raw < 0 and abs(event_lag_raw) > tolerance else 0.0
        sensor_id = event.sensor_id or event.collector_id or event.asset_key or event.src_ip or "unknown"
        rows = (
            await db.execute(
                select(TelemetrySourceHeartbeat)
                .where(
                    TelemetrySourceHeartbeat.source_type == event.source_type,
                    TelemetrySourceHeartbeat.sensor_id == sensor_id,
                    _heartbeat_environment_expr() == event.environment,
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
                    _to_utc(hb.first_seen) or now,
                    _to_utc(duplicate.first_seen) or now,
                )
                hb.last_seen = max(
                    _to_utc(hb.last_seen) or now,
                    _to_utc(duplicate.last_seen) or now,
                )
                hb.last_event_time = max(
                    _to_utc(hb.last_event_time) or event.event_time,
                    _to_utc(duplicate.last_event_time) or event.event_time,
                )
                hb.events_seen = int(hb.events_seen or 0) + int(duplicate.events_seen or 0)
                hb.tenant = hb.tenant or duplicate.tenant
                hb.site = hb.site or duplicate.site
                hb.segment = hb.segment or duplicate.segment
                hb.collector_id = hb.collector_id or duplicate.collector_id
                await db.delete(duplicate)

        if hb:
            hb.last_seen = now
            hb.last_event_time = max(_to_utc(hb.last_event_time) or event.event_time, event.event_time)
            hb.events_seen = int(hb.events_seen or 0) + 1
            hb.tenant = event.tenant or hb.tenant
            hb.site = event.site or hb.site
            hb.segment = event.segment or hb.segment
            hb.collector_id = event.collector_id or hb.collector_id
            hb.metadata_json = {
                "asset_key": event.asset_key,
                "identity_key": event.identity_key,
                "src_ip": event.src_ip,
                "dst_ip": event.dst_ip,
                "environment": event.environment,
                "classification_basis": classification_basis,
                "clock_skew_correction_seconds": skew_seconds,
            }
            return

        db.add(
            TelemetrySourceHeartbeat(
                source_type=event.source_type,
                sensor_id=sensor_id,
                tenant=event.tenant,
                site=event.site,
                segment=event.segment,
                collector_id=event.collector_id,
                first_seen=now,
                last_seen=now,
                last_event_time=event.event_time,
                events_seen=1,
                metadata_json={
                    "asset_key": event.asset_key,
                    "identity_key": event.identity_key,
                    "src_ip": event.src_ip,
                    "dst_ip": event.dst_ip,
                    "environment": event.environment,
                    "classification_basis": classification_basis,
                    "clock_skew_correction_seconds": skew_seconds,
                },
            )
        )

    @staticmethod
    async def run_once(db: AsyncSession) -> dict[str, Any]:
        if not settings.TELEMETRY_INGEST_ENABLED:
            return {"status": "disabled", "pipelines": []}

        client = OpenSearchTelemetryClient()
        if not await client.ping():
            logger.warning("Telemetry ingest: OpenSearch unreachable at %s", settings.OPENSEARCH_URL)
            return {"status": "opensearch_unreachable", "pipelines": []}

        now = _utc_now()
        batch_size = int(settings.TELEMETRY_INGEST_BATCH_SIZE)
        lookback = timedelta(minutes=int(settings.TELEMETRY_INGEST_LOOKBACK_MINUTES))
        ingest_summary: list[dict[str, Any]] = []

        asset_cache: dict[str, int | None] = {}
        identity_cache: dict[str, int | None] = {}

        for pipeline_name, source_type, index_config_key in TelemetryIngestService.PIPELINES:
            index_pattern = str(getattr(settings, index_config_key))
            state = await TelemetryIngestService._get_or_create_state(
                db, pipeline_name, source_type, index_pattern
            )

            read = 0
            parsed = 0
            dropped = 0
            errors = 0
            created = 0
            duplicates = 0
            last_error = None
            last_cursor_at = _to_utc(state.last_cursor_at) or (now - lookback)
            overlap = timedelta(seconds=max(0, int(settings.TELEMETRY_INGEST_OVERLAP_SECONDS)))
            query_since = last_cursor_at - overlap
            min_since = now - lookback
            if query_since < min_since:
                query_since = min_since
            search_after = None
            restored_sort_value = _restore_search_after_value(state.last_sort_value)
            if restored_sort_value is not None and state.last_doc_id:
                search_after = [restored_sort_value, state.last_doc_id]

            try:
                hits = await client.search(
                    index_pattern=index_pattern,
                    source_type=source_type,
                    since=query_since,
                    size=batch_size,
                    search_after=search_after,
                )
                read = len(hits)
                normalized_events: list[tuple[TelemetryEventNormalized, dict[str, Any]]] = []
                for hit in hits:
                    normalized = TelemetryNormalizer.normalize_hit(hit, source_type)
                    if not normalized:
                        dropped += 1
                        continue
                    normalized_events.append((normalized, hit))
                    parsed += 1

                ids = [event.event_id for event, _ in normalized_events]
                existing_ids: set[str] = set()
                if ids:
                    existing_rows = (
                        await db.execute(
                            select(Event.object_id).where(
                                Event.source == source_type,
                                Event.object_id.in_(ids),
                            )
                        )
                    ).scalars().all()
                    existing_ids = {str(row) for row in existing_rows if row}

                for event, hit in normalized_events:
                    if event.event_id in existing_ids:
                        duplicates += 1
                        continue
                    try:
                        asset_id = await TelemetryIngestService._resolve_asset_id(
                            db, event, asset_cache
                        )
                        identity_id = await TelemetryIngestService._resolve_identity_id(
                            db, event, identity_cache
                        )

                        db.add(
                            Event(
                                event_type=event.event_type,
                                subject_id=event.identity_key,
                                object_id=event.event_id,
                                source=event.source_type,
                                severity=event.severity,
                                details=event.details,
                                raw_data={
                                    "environment": event.environment,
                                    "tenant": event.tenant,
                                    "site": event.site,
                                    "segment": event.segment,
                                    "asset_key": event.asset_key,
                                    "identity_key": event.identity_key,
                                    "src_ip": event.src_ip,
                                    "dst_ip": event.dst_ip,
                                    "src_port": event.src_port,
                                    "dst_port": event.dst_port,
                                    "protocol": event.protocol,
                                    "action": event.action,
                                    "bytes_in": event.bytes_in,
                                    "bytes_out": event.bytes_out,
                                    "sensor_id": event.sensor_id,
                                    "collector_id": event.collector_id,
                                    "raw_ref": event.raw_ref,
                                },
                                asset_id=asset_id,
                                identity_id=identity_id,
                                timestamp=event.event_time,
                            )
                        )
                        await TelemetryIngestService._upsert_observed_session(
                            db,
                            identity_id=identity_id,
                            asset_id=asset_id,
                            source_type=source_type,
                            event_time=event.event_time,
                            identity_key=event.identity_key,
                        )
                        await TelemetryIngestService._upsert_source_heartbeat(db, event, now=now)
                        created += 1
                    except Exception as exc:  # per-event failure must not break pipeline
                        logger.exception("Telemetry ingest event failure pipeline=%s event=%s", pipeline_name, event.event_id)
                        errors += 1
                        last_error = str(exc)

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
                logger.exception("Telemetry ingest pipeline failed: %s", pipeline_name)
                errors += 1
                last_error = str(exc)
                state.last_error = str(exc)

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
            if state.last_cursor_at:
                state.lag_seconds = max(0.0, (now - _to_utc(state.last_cursor_at)).total_seconds())
            else:
                state.lag_seconds = None

            ingest_summary.append(
                {
                    "pipeline_name": pipeline_name,
                    "source_type": source_type,
                    "index_pattern": index_pattern,
                    "read": read,
                    "parsed": parsed,
                    "dropped": dropped,
                    "error": errors,
                    "created_events": created,
                    "duplicates": duplicates,
                    "last_cursor_at": state.last_cursor_at.isoformat() if state.last_cursor_at else None,
                    "lag_seconds": state.lag_seconds,
                    "last_success_at": state.last_success_at.isoformat() if state.last_success_at else None,
                    "last_error": last_error,
                }
            )

        await db.commit()
        return {"status": "ok", "pipelines": ingest_summary, "generated_at": now.isoformat()}


class TelemetryObservabilityService:
    @staticmethod
    async def get_pipeline_metrics(db: AsyncSession) -> list[TelemetryPipelineState]:
        rows = (
            await db.execute(
                select(TelemetryPipelineState).order_by(TelemetryPipelineState.pipeline_name.asc())
            )
        ).scalars().all()
        return list(rows)

    @staticmethod
    async def _query_source_heartbeats(
        db: AsyncSession,
        *,
        environment: str = "prod",
    ) -> list[TelemetrySourceHeartbeat]:
        query = select(TelemetrySourceHeartbeat)
        if environment in {"prod", "lab"}:
            query = query.where(_heartbeat_environment_expr() == environment)
        rows = (
            await db.execute(
                query.order_by(
                    TelemetrySourceHeartbeat.last_seen.desc().nullslast(),
                    TelemetrySourceHeartbeat.id.desc(),
                )
            )
        ).scalars().all()
        return list(rows)

    @staticmethod
    def _dedupe_heartbeats(rows: list[TelemetrySourceHeartbeat]) -> list[TelemetrySourceHeartbeat]:
        deduped: list[TelemetrySourceHeartbeat] = []
        seen: set[tuple[str, str, str]] = set()
        for row in rows:
            metadata = row.metadata_json if isinstance(row.metadata_json, dict) else {}
            row_environment = _normalize_environment(metadata.get("environment"))
            key = (str(row.source_type or ""), str(row.sensor_id or ""), row_environment)
            if key in seen:
                continue
            seen.add(key)
            deduped.append(row)
        return deduped

    @staticmethod
    def classify_source(
        last_seen: datetime | None,
        *,
        last_event_time: datetime | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> tuple[str, float | None, float | None, str]:
        if not last_seen:
            return "offline", None, None, "offline"
        now = _utc_now()
        lag_raw = (now - _to_utc(last_seen)).total_seconds()
        clock_skew_seconds = None
        tolerance = float(settings.TELEMETRY_CLOCK_SKEW_TOLERANCE_SECONDS)
        if lag_raw < 0 and abs(lag_raw) > tolerance:
            clock_skew_seconds = abs(lag_raw)
        if last_event_time is not None:
            event_lag_raw = (now - _to_utc(last_event_time)).total_seconds()
            if event_lag_raw < 0 and abs(event_lag_raw) > tolerance:
                clock_skew_seconds = max(clock_skew_seconds or 0.0, abs(event_lag_raw))
        if isinstance(metadata, dict):
            metadata_skew = _to_int(metadata.get("clock_skew_correction_seconds"))
            if metadata_skew is not None and metadata_skew > tolerance:
                clock_skew_seconds = max(clock_skew_seconds or 0.0, float(metadata_skew))
        lag = max(0.0, lag_raw)
        healthy_window = max(60, int(settings.TELEMETRY_ONLINE_WINDOW_MINUTES) * 60)
        stale_window = healthy_window * 3
        if lag <= healthy_window:
            status = "healthy"
        elif lag <= stale_window:
            status = "stale"
        else:
            status = "offline"
        quality_status = "clock_skew" if clock_skew_seconds is not None else status
        return status, lag, clock_skew_seconds, quality_status

    @staticmethod
    def _is_legacy_offline(status: str, lag_seconds: float | None) -> bool:
        if status != "offline" or lag_seconds is None:
            return False
        return lag_seconds > float(settings.TELEMETRY_LEGACY_OFFLINE_HOURS * 3600)

    @staticmethod
    async def get_source_snapshots(
        db: AsyncSession,
        *,
        environment: str = "prod",
        view: str = "operational",
    ) -> dict[str, Any]:
        now = _utc_now()
        rows = await TelemetryObservabilityService._query_source_heartbeats(db, environment=environment)
        deduped = TelemetryObservabilityService._dedupe_heartbeats(rows)
        pipeline_rows = await TelemetryObservabilityService.get_pipeline_metrics(db)
        pipeline_new_doc_by_source: dict[str, datetime | None] = {}
        pipeline_success_by_source: dict[str, datetime | None] = {}
        for pipeline in pipeline_rows:
            source = str(pipeline.source_type or "").strip().lower()
            if not source:
                continue
            metadata = pipeline.metadata_json if isinstance(pipeline.metadata_json, dict) else {}
            candidate_new_doc = max(
                [
                    candidate
                    for candidate in (
                        _parse_datetime(metadata.get("last_new_doc_at")),
                        _to_utc(pipeline.last_cursor_at),
                    )
                    if candidate is not None
                ],
                default=None,
            )
            current_new_doc = pipeline_new_doc_by_source.get(source)
            if candidate_new_doc is not None and (current_new_doc is None or candidate_new_doc > current_new_doc):
                pipeline_new_doc_by_source[source] = candidate_new_doc

            candidate_success = _to_utc(pipeline.last_success_at)
            current_success = pipeline_success_by_source.get(source)
            if candidate_success is not None and (current_success is None or candidate_success > current_success):
                pipeline_success_by_source[source] = candidate_success

        items: list[dict[str, Any]] = []
        legacy_hidden_count = 0
        clock_skew_sources = 0
        for row in deduped:
            metadata = row.metadata_json if isinstance(row.metadata_json, dict) else {}
            status, lag, clock_skew_seconds, quality_status = TelemetryObservabilityService.classify_source(
                row.last_seen,
                last_event_time=row.last_event_time,
                metadata=metadata,
            )
            is_legacy = TelemetryObservabilityService._is_legacy_offline(status, lag)
            if view == "operational" and is_legacy:
                legacy_hidden_count += 1
                continue
            if clock_skew_seconds is not None:
                clock_skew_sources += 1
            classification_basis = str(metadata.get("classification_basis") or "").strip().lower()
            if classification_basis not in {"payload", "sensor_map", "source_system_map", "cidr", "unknown"}:
                classification_basis = "payload" if (row.site or row.segment) else "unknown"
            source_key = str(row.source_type or "").strip().lower()
            last_new_doc_ref = _to_utc(row.last_event_time) or pipeline_new_doc_by_source.get(source_key)
            minutes_since_last_new_doc = None
            if last_new_doc_ref is not None:
                minutes_since_last_new_doc = round(max(0.0, (now - last_new_doc_ref).total_seconds()) / 60.0, 1)
            minutes_since_last_success = None
            last_success_ref = pipeline_success_by_source.get(source_key)
            if last_success_ref is not None:
                minutes_since_last_success = round(max(0.0, (now - last_success_ref).total_seconds()) / 60.0, 1)
            items.append(
                {
                    "row": row,
                    "status": status,
                    "raw_status": status,
                    "lag_seconds": lag,
                    "clock_skew_seconds": clock_skew_seconds,
                    "quality_status": quality_status,
                    "minutes_since_last_new_doc": minutes_since_last_new_doc,
                    "minutes_since_last_success": minutes_since_last_success,
                    "classification_basis": classification_basis,
                }
            )
        return {
            "items": items,
            "legacy_hidden_count": legacy_hidden_count,
            "clock_skew_sources": clock_skew_sources,
        }

    @staticmethod
    async def get_source_heartbeats(
        db: AsyncSession,
        *,
        environment: str = "prod",
        view: str = "operational",
    ) -> list[TelemetrySourceHeartbeat]:
        snapshots = await TelemetryObservabilityService.get_source_snapshots(
            db,
            environment=environment,
            view=view,
        )
        return [item["row"] for item in snapshots["items"]]

    @staticmethod
    async def get_operational_health_summary(
        db: AsyncSession,
        *,
        environment: str = "prod",
        view: str = "operational",
    ) -> dict[str, Any]:
        snapshots = await TelemetryObservabilityService.get_source_snapshots(
            db,
            environment=environment,
            view=view,
        )
        healthy = 0
        stale = 0
        offline = 0
        last_ingest_at: datetime | None = None

        for source in snapshots["items"]:
            quality_status = str(source.get("quality_status") or source.get("status") or "offline")
            if quality_status == "healthy":
                healthy += 1
            elif quality_status == "stale":
                stale += 1
            else:
                offline += 1

            row = source.get("row")
            if row is not None:
                for candidate in (_to_utc(getattr(row, "last_event_time", None)), _to_utc(getattr(row, "last_seen", None))):
                    if candidate is not None and (last_ingest_at is None or candidate > last_ingest_at):
                        last_ingest_at = candidate

        for pipeline in await TelemetryObservabilityService.get_pipeline_metrics(db):
            metadata = pipeline.metadata_json if isinstance(pipeline.metadata_json, dict) else {}
            for candidate in (
                _to_utc(pipeline.last_ingest_at),
                _parse_datetime(metadata.get("last_new_doc_at")),
                _to_utc(pipeline.last_cursor_at),
                _to_utc(pipeline.last_success_at),
            ):
                if candidate is not None and (last_ingest_at is None or candidate > last_ingest_at):
                    last_ingest_at = candidate

        return {
            "healthy_sources": healthy,
            "stale_sources": stale,
            "offline_sources": offline,
            "last_ingest_at": last_ingest_at,
        }

    @staticmethod
    async def get_discovery_summary(
        db: AsyncSession,
        *,
        hours: int = 24,
        environment: str = "prod",
    ) -> dict[str, Any]:
        now = _utc_now()
        since = now - timedelta(hours=hours)
        discovery_sources = {"flow", "dhcp", "dns"}

        observation_filters = [AssetObservation.source_type.in_(tuple(discovery_sources))]
        observed_asset_filters = []
        if environment in {"prod", "lab"}:
            observation_filters.append(func.coalesce(AssetObservation.environment, "prod") == environment)
            observed_asset_filters.append(ObservedAsset.environment == environment)

        asset_observations_total = (
            await db.execute(select(func.count(AssetObservation.id)).where(and_(*observation_filters)))
        ).scalar() or 0
        asset_observations_24h = (
            await db.execute(
                select(func.count(AssetObservation.id)).where(
                    and_(*observation_filters, AssetObservation.observed_at >= since)
                )
            )
        ).scalar() or 0
        last_observation_at = (
            await db.execute(
                select(func.max(AssetObservation.observed_at)).where(and_(*observation_filters))
            )
        ).scalar()
        last_observation_at = _to_utc(last_observation_at)

        observed_assets_total = (
            await db.execute(select(func.count(ObservedAsset.id)).where(*observed_asset_filters))
        ).scalar() or 0
        observed_assets_24h = (
            await db.execute(
                select(func.count(ObservedAsset.id)).where(
                    *(observed_asset_filters + [ObservedAsset.last_seen >= since])
                )
            )
        ).scalar() or 0

        snapshots = await TelemetryObservabilityService.get_source_snapshots(
            db,
            environment=environment,
            view="audit",
        )
        known_collectors = 0
        collectors_with_signal_24h = 0
        legacy_collectors_hidden = 0
        last_collector_signal_at: datetime | None = None
        for snapshot in snapshots["items"]:
            row = snapshot.get("row")
            source_type = str(getattr(row, "source_type", "") or "").strip().lower()
            if source_type not in discovery_sources:
                continue
            known_collectors += 1
            last_signal = _to_utc(getattr(row, "last_event_time", None)) or _to_utc(getattr(row, "last_seen", None))
            if last_signal is not None and (last_collector_signal_at is None or last_signal > last_collector_signal_at):
                last_collector_signal_at = last_signal
            if last_signal is not None and last_signal >= since:
                collectors_with_signal_24h += 1
            if TelemetryObservabilityService._is_legacy_offline(
                str(snapshot.get("status") or "offline"),
                float(snapshot.get("lag_seconds")) if snapshot.get("lag_seconds") is not None else None,
            ):
                legacy_collectors_hidden += 1

        return {
            "observed_assets_total": int(observed_assets_total),
            "observed_assets_24h": int(observed_assets_24h),
            "asset_observations_total": int(asset_observations_total),
            "asset_observations_24h": int(asset_observations_24h),
            "last_observation_at": last_observation_at,
            "known_collectors": int(known_collectors),
            "collectors_with_signal_24h": int(collectors_with_signal_24h),
            "collectors_without_signal_24h": max(0, int(known_collectors) - int(collectors_with_signal_24h)),
            "legacy_collectors_hidden": int(legacy_collectors_hidden),
            "last_collector_signal_at": last_collector_signal_at,
        }

    @staticmethod
    async def get_open_clock_skew_alert_count(
        db: AsyncSession,
        *,
        environment: str = "prod",
    ) -> int:
        query = select(func.count(Alert.id)).where(
            Alert.rule_name == "telemetry_clock_skew",
            Alert.is_resolved.is_(False),
        )
        if environment in {"prod", "lab"}:
            query = query.where(func.coalesce(Alert.environment, "prod") == environment)
        return int((await db.execute(query)).scalar() or 0)

    @staticmethod
    async def list_ntp_incidents(
        db: AsyncSession,
        *,
        environment: str = "prod",
        include_resolved: bool = True,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        query = select(Alert).where(Alert.rule_name == "telemetry_clock_skew")
        if not include_resolved:
            query = query.where(Alert.is_resolved.is_(False))
        if environment in {"prod", "lab"}:
            query = query.where(func.coalesce(Alert.environment, "prod") == environment)
        query = query.order_by(Alert.created_at.desc()).limit(limit)
        alerts = (await db.execute(query)).scalars().all()

        heartbeats = await TelemetryObservabilityService._query_source_heartbeats(db, environment=environment)
        heartbeat_by_source: dict[tuple[str, str, str], TelemetrySourceHeartbeat] = {}
        for heartbeat in TelemetryObservabilityService._dedupe_heartbeats(heartbeats):
            metadata = heartbeat.metadata_json if isinstance(heartbeat.metadata_json, dict) else {}
            env = _normalize_environment(metadata.get("environment"))
            key = (str(heartbeat.source_type or ""), str(heartbeat.sensor_id or ""), env)
            if key not in heartbeat_by_source:
                heartbeat_by_source[key] = heartbeat

        now = _utc_now()
        incidents: list[dict[str, Any]] = []
        for alert in alerts:
            title = str(alert.title or "")
            source_type = "unknown"
            sensor_id = "unknown"
            marker = "Telemetry Clock Skew: "
            if title.startswith(marker):
                source_spec = title[len(marker) :]
                if ":" in source_spec:
                    source_type, sensor_id = source_spec.split(":", 1)
                    source_type = source_type.strip() or "unknown"
                    sensor_id = sensor_id.strip() or "unknown"
            env = str(alert.environment or "prod").strip().lower() or "prod"
            hb = heartbeat_by_source.get((source_type, sensor_id, env))
            metadata = hb.metadata_json if hb is not None and isinstance(hb.metadata_json, dict) else {}
            _, _, clock_skew_seconds, quality_status = TelemetryObservabilityService.classify_source(
                hb.last_seen if hb is not None else None,
                last_event_time=(hb.last_event_time if hb is not None else None),
                metadata=metadata,
            )
            opened_at = _to_utc(alert.created_at)
            resolved_at = _to_utc(alert.resolved_at)
            end_at = resolved_at or now
            duration_seconds = None
            if opened_at is not None:
                duration_seconds = max(0.0, (end_at - opened_at).total_seconds())
            incidents.append(
                {
                    "alert_id": int(alert.id),
                    "source_type": source_type,
                    "sensor_id": sensor_id,
                    "environment": env,
                    "status": "resolved" if bool(alert.is_resolved) else "open",
                    "severity": str(alert.severity or "high"),
                    "title": title,
                    "description": alert.description,
                    "opened_at": opened_at,
                    "resolved_at": resolved_at,
                    "duration_seconds": duration_seconds,
                    "clock_skew_seconds": clock_skew_seconds,
                    "quality_status": quality_status,
                }
            )
        return incidents

    @staticmethod
    async def check_dataprepper() -> bool | None:
        if not settings.DATAPREPPER_HEALTH_URL:
            return None
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                response = await client.get(settings.DATAPREPPER_HEALTH_URL)
                return 200 <= response.status_code < 300
        except Exception:
            return False

    @staticmethod
    async def get_coverage_report(
        db: AsyncSession,
        *,
        hours: int = 24,
        environment: str = "prod",
    ) -> dict[str, Any]:
        now = _utc_now()
        since = now - timedelta(hours=hours)
        telemetry_sources = ("flow", "zeek", "suricata", "endpoint")
        observation_sources = ("flow", "dhcp", "dns")

        assets = (
            await db.execute(
                select(Asset.id, Asset.name, Asset.hostname, Asset.ip, Asset.subnet, Asset.tenant)
                .where(*ProductScopeService.product_asset_filters(Asset))
                .order_by(
                    Asset.id.asc()
                )
            )
        ).all()
        asset_ids = [int(row.id) for row in assets]

        def normalize_segment(value: Any) -> str:
            text = str(value or "").strip().lower()
            if text in {"", "unknown", "n/a", "na", "none", "null", "-"}:
                return "unknown"
            return text

        def collect_candidate_ips(*values: Any) -> list[str]:
            candidates: list[str] = []
            seen: set[str] = set()
            for value in values:
                text = str(value or "").strip()
                if not text:
                    continue
                try:
                    normalized = str(ip_address(text))
                except ValueError:
                    continue
                if normalized in seen:
                    continue
                seen.add(normalized)
                candidates.append(normalized)
            return candidates

        asset_map = {
            int(row.id): {
                "name": (row.name or "").strip().lower(),
                "hostname": (row.hostname or "").strip().lower(),
                "ip": (row.ip or "").strip(),
                "segment": normalize_segment(row.subnet),
                "tenant": (row.tenant or "").strip().lower() or None,
            }
            for row in assets
        }

        latest_telemetry = await AssetOnlineStatusService.get_last_telemetry_by_asset_id(
            db,
            asset_ids,
            environment=environment,
        )

        env_filter = None
        if environment in {"prod", "lab"}:
            env_filter = environment

        base_filters = [
            Event.asset_id.isnot(None),
            Event.source.in_(telemetry_sources),
            Event.timestamp >= since,
        ]
        if env_filter:
            base_filters.append(func.coalesce(Event.raw_data["environment"].astext, "prod") == env_filter)

        aggregated = (
            await db.execute(
                select(
                    Event.asset_id,
                    func.max(Event.timestamp).label("last_signal_at"),
                    func.array_agg(func.distinct(Event.source)).label("signal_sources"),
                )
                .where(and_(*base_filters))
                .group_by(Event.asset_id)
            )
        ).all()

        latest_rows = (
            await db.execute(
                select(Event.asset_id, Event.raw_data, Event.timestamp)
                .where(and_(*base_filters))
                .order_by(Event.asset_id.asc(), Event.timestamp.desc())
            )
        ).all()
        latest_by_asset: dict[int, dict[str, Any]] = {}
        for asset_id, raw_data, _ in latest_rows:
            if asset_id is None:
                continue
            key = int(asset_id)
            if key in latest_by_asset:
                continue
            latest_by_asset[key] = raw_data if isinstance(raw_data, dict) else {}

        signal_by_asset: dict[int, dict[str, Any]] = {}
        for row in aggregated:
            if row.asset_id is None:
                continue
            aid = int(row.asset_id)
            signal_sources = sorted({str(src) for src in (row.signal_sources or []) if src})
            last_raw = latest_by_asset.get(aid, {})
            asset_info = asset_map.get(aid, {})
            raw_asset_key = str(last_raw.get("asset_key") or "").strip().lower()
            raw_src_ip = str(last_raw.get("src_ip") or "").strip()
            raw_dst_ip = str(last_raw.get("dst_ip") or "").strip()

            if raw_asset_key and raw_asset_key in {
                asset_info.get("name", ""),
                asset_info.get("hostname", ""),
            }:
                match_quality = "exact_asset_key"
            elif asset_info.get("ip") and asset_info.get("ip") in {raw_src_ip, raw_dst_ip}:
                match_quality = "ip_match"
            else:
                match_quality = "linked_by_enrichment"
            classification_basis = str(last_raw.get("classification_basis") or "").strip().lower()
            if classification_basis not in {"payload", "sensor_map", "source_system_map", "cidr", "unknown"}:
                classification_basis = (
                    "payload" if (str(last_raw.get("site") or "").strip() or str(last_raw.get("segment") or "").strip()) else "unknown"
                )

            signal_by_asset[aid] = {
                "last_signal_at": _to_utc(row.last_signal_at),
                "signal_sources": signal_sources,
                "match_quality": match_quality,
                "segment": normalize_segment(last_raw.get("segment")),
                "classification_basis": classification_basis,
            }

        observation_filters = [
            AssetObservation.asset_id.isnot(None),
            AssetObservation.observed_at >= since,
            AssetObservation.source_type.in_(observation_sources),
        ]
        if env_filter:
            observation_filters.append(func.coalesce(AssetObservation.environment, "prod") == env_filter)

        observation_rows = (
            await db.execute(
                select(
                    AssetObservation.asset_id,
                    func.max(AssetObservation.observed_at).label("last_signal_at"),
                    func.array_agg(func.distinct(AssetObservation.source_type)).label("signal_sources"),
                )
                .where(and_(*observation_filters))
                .group_by(AssetObservation.asset_id)
            )
        ).all()

        latest_observation_rows = (
            await db.execute(
                select(
                    AssetObservation.asset_id,
                    AssetObservation.match_status,
                    AssetObservation.observed_at,
                    AssetObservation.segment,
                    AssetObservation.classification_basis,
                    AssetObservation.src_ip,
                    AssetObservation.dst_ip,
                )
                .where(and_(*observation_filters))
                .order_by(AssetObservation.asset_id.asc(), AssetObservation.observed_at.desc())
            )
        ).all()
        latest_observation_by_asset: dict[int, dict[str, Any]] = {}
        for (
            asset_id,
            match_status,
            observed_at,
            segment,
            classification_basis,
            obs_src_ip,
            obs_dst_ip,
        ) in latest_observation_rows:
            if asset_id is None:
                continue
            aid = int(asset_id)
            if aid in latest_observation_by_asset:
                continue
            normalized_basis = str(classification_basis or "").strip().lower()
            if normalized_basis not in {"payload", "sensor_map", "source_system_map", "cidr", "unknown"}:
                normalized_basis = "unknown"
            latest_observation_by_asset[aid] = {
                "match_status": str(match_status or "pending"),
                "observed_at": _to_utc(observed_at),
                "segment": normalize_segment(segment),
                "classification_basis": normalized_basis,
                "src_ip": str(obs_src_ip or "").strip() or None,
                "dst_ip": str(obs_dst_ip or "").strip() or None,
            }

        for row in observation_rows:
            if row.asset_id is None:
                continue
            aid = int(row.asset_id)
            observation_sources_seen = sorted({str(src) for src in (row.signal_sources or []) if src})
            latest_signal_at = _to_utc(row.last_signal_at)
            existing = signal_by_asset.get(aid)
            match_status = latest_observation_by_asset.get(aid, {}).get("match_status")
            obs_quality = (
                "observation_matched"
                if match_status == "matched"
                else "observation_ambiguous"
                if match_status == "ambiguous"
                else "observation_unresolved"
            )
            if existing:
                merged_sources = sorted(set(existing.get("signal_sources") or []).union(observation_sources_seen))
                existing["signal_sources"] = merged_sources
                existing_last = _to_utc(existing.get("last_signal_at"))
                if latest_signal_at and (existing_last is None or latest_signal_at > existing_last):
                    existing["last_signal_at"] = latest_signal_at
                    existing["match_quality"] = obs_quality
                    existing["segment"] = latest_observation_by_asset.get(aid, {}).get("segment", "unknown")
                    existing["classification_basis"] = latest_observation_by_asset.get(aid, {}).get(
                        "classification_basis",
                        "unknown",
                    )
            else:
                signal_by_asset[aid] = {
                    "last_signal_at": latest_signal_at,
                    "signal_sources": observation_sources_seen,
                    "match_quality": obs_quality,
                    "segment": latest_observation_by_asset.get(aid, {}).get("segment", "unknown"),
                    "classification_basis": latest_observation_by_asset.get(aid, {}).get("classification_basis", "unknown"),
                }

        by_segment_acc: dict[str, dict[str, int]] = {}
        gap_reason_acc: dict[str, dict[str, int]] = {}
        assets_with_signal_24h = 0
        unclassified_assets = 0
        classified_by_cidr_count = 0
        classified_by_sensor_map_count = 0
        classified_by_source_system_count = 0
        rules_cache: dict[str, list[Any]] = {}
        for aid, info in asset_map.items():
            inventory_segment = normalize_segment(info["segment"])
            signal_segment = normalize_segment(signal_by_asset.get(aid, {}).get("segment"))
            classification_basis = str(signal_by_asset.get(aid, {}).get("classification_basis") or "unknown")
            if classification_basis not in {"payload", "sensor_map", "source_system_map", "cidr", "unknown"}:
                classification_basis = "unknown"

            segment = inventory_segment if inventory_segment != "unknown" else signal_segment
            if segment == "unknown":
                latest_event_raw = latest_by_asset.get(aid, {})
                latest_observation_raw = latest_observation_by_asset.get(aid, {})
                candidate_ips = collect_candidate_ips(
                    info.get("ip"),
                    latest_event_raw.get("src_ip"),
                    latest_event_raw.get("dst_ip"),
                    latest_observation_raw.get("src_ip"),
                    latest_observation_raw.get("dst_ip"),
                )
                for candidate_ip in candidate_ips:
                    cidr_context = await ObservationContextService.classify_asset_ip_by_cidr(
                        db,
                        environment=environment,
                        tenant=info.get("tenant"),
                        ip_value=candidate_ip,
                        rules_cache=rules_cache,
                    )
                    cidr_segment = normalize_segment(cidr_context.segment)
                    if cidr_segment != "unknown":
                        segment = cidr_segment
                        classification_basis = "cidr"
                        break

            if segment == "unknown":
                unclassified_assets += 1
            elif classification_basis == "sensor_map":
                classified_by_sensor_map_count += 1
            elif classification_basis == "source_system_map":
                classified_by_source_system_count += 1
            elif classification_basis == "cidr":
                classified_by_cidr_count += 1
            seg = by_segment_acc.setdefault(
                segment,
                {"total_assets": 0, "assets_with_signal_24h": 0},
            )
            reason_bucket = gap_reason_acc.setdefault(
                segment,
                {"sem_sinal": 0, "sem_contexto": 0, "conflito_matching": 0},
            )
            seg["total_assets"] += 1
            last_signal_at = _to_utc(latest_telemetry.get(aid))
            has_signal_24h = bool(last_signal_at and last_signal_at >= since)
            if has_signal_24h:
                assets_with_signal_24h += 1
                seg["assets_with_signal_24h"] += 1
            else:
                reason_bucket["sem_sinal"] += 1

            if segment == "unknown" or classification_basis == "unknown":
                reason_bucket["sem_contexto"] += 1

            match_quality = str(signal_by_asset.get(aid, {}).get("match_quality") or "")
            if match_quality == "observation_ambiguous":
                reason_bucket["conflito_matching"] += 1

        by_segment = []
        gaps = []
        for segment, item in sorted(by_segment_acc.items(), key=lambda kv: kv[0]):
            total_assets = int(item["total_assets"])
            signal_assets = int(item["assets_with_signal_24h"])
            assets_without_signal = max(0, total_assets - signal_assets)
            coverage_pct = round((signal_assets / total_assets * 100.0) if total_assets else 0.0, 1)
            by_segment.append(
                {
                    "segment": segment,
                    "total_assets": total_assets,
                    "assets_with_signal_24h": signal_assets,
                    "coverage_pct": coverage_pct,
                }
            )
            reasons = gap_reason_acc.get(segment, {})
            top_reasons = [
                {"reason": reason, "count": int(count)}
                for reason, count in sorted(reasons.items(), key=lambda kv: kv[1], reverse=True)
                if int(count) > 0
            ][:3]
            if assets_without_signal > 0 or top_reasons:
                gaps.append(
                    {
                        "segment": segment,
                        "total_assets": total_assets,
                        "assets_without_signal": assets_without_signal,
                        "top_reasons": top_reasons,
                    }
                )

        observed_filters = []
        if env_filter:
            observed_filters.append(ObservedAsset.environment == env_filter)
        observed_assets_total = (
            await db.execute(
                select(func.count(ObservedAsset.id)).where(*observed_filters)
            )
        ).scalar() or 0
        observed_assets_with_signal_24h = (
            await db.execute(
                select(func.count(ObservedAsset.id)).where(
                    *observed_filters,
                    ObservedAsset.last_seen >= since,
                )
            )
        ).scalar() or 0
        observed_linked_count = (
            await db.execute(
                select(func.count(func.distinct(ObservedAssetLink.observed_asset_id)))
                .join(ObservedAsset, ObservedAsset.id == ObservedAssetLink.observed_asset_id)
                .where(
                    *(observed_filters if observed_filters else []),
                    ObservedAssetLink.is_active.is_(True),
                )
            )
        ).scalar() or 0
        observed_only_assets = max(0, int(observed_assets_total) - int(observed_linked_count))

        total_assets = len(asset_map)
        coverage_pct = round((int(assets_with_signal_24h) / total_assets * 100.0) if total_assets else 0.0, 1)
        matching_conflicts_filters = [
            AssetObservation.observed_at >= since,
            AssetObservation.match_status == "ambiguous",
        ]
        if env_filter:
            matching_conflicts_filters.append(func.coalesce(AssetObservation.environment, "prod") == env_filter)
        matching_conflicts = (
            await db.execute(
                select(func.count(AssetObservation.id)).where(and_(*matching_conflicts_filters))
            )
        ).scalar() or 0
        inventory_base = {
            "total_assets": int(total_assets),
            "assets_with_signal_24h": int(assets_with_signal_24h),
            "coverage_pct": coverage_pct,
        }
        observed_base = {
            "observed_assets_total": int(observed_assets_total),
            "observed_assets_with_signal_24h": int(observed_assets_with_signal_24h),
            "observed_only_assets": int(observed_only_assets),
        }
        classification = {
            "matching_conflicts": int(matching_conflicts),
            "unclassified_assets": int(unclassified_assets),
            "classified_by_cidr_count": int(classified_by_cidr_count),
            "classified_by_sensor_map_count": int(classified_by_sensor_map_count),
            "classified_by_source_system_count": int(classified_by_source_system_count),
        }
        return {
            "total_assets": inventory_base["total_assets"],
            "assets_with_signal_24h": inventory_base["assets_with_signal_24h"],
            "coverage_pct": inventory_base["coverage_pct"],
            "observed_assets_total": observed_base["observed_assets_total"],
            "observed_assets_with_signal_24h": observed_base["observed_assets_with_signal_24h"],
            "observed_only_assets": observed_base["observed_only_assets"],
            "matching_conflicts": classification["matching_conflicts"],
            "unclassified_assets": classification["unclassified_assets"],
            "classified_by_cidr_count": classification["classified_by_cidr_count"],
            "classified_by_sensor_map_count": classification["classified_by_sensor_map_count"],
            "classified_by_source_system_count": classification["classified_by_source_system_count"],
            "inventory_base": inventory_base,
            "observed_base": observed_base,
            "classification": classification,
            "by_segment": by_segment,
            "gaps": gaps,
            "generated_at": now,
        }
