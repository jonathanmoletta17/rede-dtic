import logging
from datetime import datetime, timedelta, timezone
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.config import settings
from app.models.security import Alert, Event
from app.models.identity import Identity
from app.models.asset import Asset
from app.models.telemetry import TelemetrySourceHeartbeat

logger = logging.getLogger(__name__)


class AlertService:
    CLOCK_SKEW_RULE_NAME = "telemetry_clock_skew"

    @staticmethod
    async def run_rules(db: AsyncSession):
        """Execute security alert rules."""
        await AlertService._rule_account_lockout(db)
        await AlertService._rule_failed_logon_spike(db)
        await AlertService._rule_bruteforce_success(db)
        await AlertService._rule_beaconing_basic(db)
        await AlertService._rule_ioc_communication(db)
        await AlertService._rule_endpoint_heartbeat_lost(db)
        await AlertService._rule_telemetry_clock_skew(db)
        await db.commit()

    @staticmethod
    async def _has_open_alert(
        db: AsyncSession,
        rule_name: str,
        identity_id: int | None = None,
        asset_id: int | None = None,
        title: str | None = None,
        environment: str | None = None,
    ) -> bool:
        query = select(Alert).where(Alert.rule_name == rule_name, Alert.is_resolved == False)
        if identity_id is not None:
            query = query.where(Alert.identity_id == identity_id)
        if asset_id is not None:
            query = query.where(Alert.asset_id == asset_id)
        if title:
            query = query.where(Alert.title == title)
        if environment:
            query = query.where(func.coalesce(Alert.environment, "prod") == environment)
        existing = (await db.execute(query.limit(1))).scalar_one_or_none()
        return existing is not None

    @staticmethod
    async def _rule_account_lockout(db: AsyncSession):
        """Alert on accounts with active lockout in the last 20 minutes."""
        window = datetime.now(timezone.utc) - timedelta(minutes=20)
        result = await db.execute(
            select(Event)
            .where(
                Event.event_type == "account_lockout",
                Event.timestamp >= window,
            )
        )
        events = result.scalars().all()

        for event in events:
            identity = (await db.execute(
                select(Identity).where(Identity.username == event.subject_id)
            )).scalar_one_or_none()

            if not identity:
                continue

            existing = (await db.execute(
                select(Alert).where(
                    Alert.rule_name == "account_lockout",
                    Alert.identity_id == identity.id,
                    Alert.is_resolved == False,
                )
            )).scalar_one_or_none()

            if not existing:
                db.add(Alert(
                    title=f"Account Lockout: {identity.username}",
                    severity="high",
                    description=f"Conta {identity.username} bloqueada no AD",
                    rule_name="account_lockout",
                    environment="prod",
                    identity_id=identity.id,
                ))

    @staticmethod
    async def _rule_failed_logon_spike(db: AsyncSession):
        """Alert when a user has 5+ failed logons in 15 minutes."""
        window = datetime.now(timezone.utc) - timedelta(minutes=15)
        result = await db.execute(
            select(Event.subject_id, func.count(Event.id))
            .where(
                Event.event_type == "failed_logon",
                Event.timestamp >= window,
            )
            .group_by(Event.subject_id)
            .having(func.count(Event.id) >= 5)
        )
        spikes = result.all()

        for subject_id, count in spikes:
            identity = (await db.execute(
                select(Identity).where(Identity.username == subject_id)
            )).scalar_one_or_none()

            if not identity:
                continue

            existing = (await db.execute(
                select(Alert).where(
                    Alert.rule_name == "failed_logon_spike",
                    Alert.identity_id == identity.id,
                    Alert.is_resolved == False,
                )
            )).scalar_one_or_none()

            if not existing:
                db.add(Alert(
                    title=f"Failed Logon Spike: {identity.username}",
                    severity="medium",
                    description=f"{count} falhas de logon nos últimos 15 minutos",
                    rule_name="failed_logon_spike",
                    environment="prod",
                    identity_id=identity.id,
                ))

    @staticmethod
    async def _rule_bruteforce_success(db: AsyncSession):
        """
        Brute-force pattern:
        same user has >=5 failed logons and then a success in <=20 minutes.
        """
        window = datetime.now(timezone.utc) - timedelta(minutes=20)
        failed_rows = (
            await db.execute(
                select(Event.subject_id, func.count(Event.id))
                .where(
                    Event.event_type == "failed_logon",
                    Event.timestamp >= window,
                    Event.subject_id.isnot(None),
                )
                .group_by(Event.subject_id)
                .having(func.count(Event.id) >= 5)
            )
        ).all()

        for subject_id, failed_count in failed_rows:
            if not subject_id:
                continue
            last_success = (
                await db.execute(
                    select(func.max(Event.timestamp)).where(
                        Event.event_type == "logon_success",
                        Event.subject_id == subject_id,
                        Event.timestamp >= window,
                    )
                )
            ).scalar_one_or_none()
            if not last_success:
                continue

            identity = (
                await db.execute(
                    select(Identity).where(Identity.username == subject_id).limit(1)
                )
            ).scalar_one_or_none()
            if not identity:
                continue

            if await AlertService._has_open_alert(
                db,
                rule_name="bruteforce_then_success",
                identity_id=identity.id,
                environment="prod",
            ):
                continue

            db.add(
                Alert(
                    title=f"Brute Force + Success: {identity.username}",
                    severity="high",
                    description=f"{int(failed_count)} falhas seguidas de logon bem-sucedido em <=20 minutos.",
                    rule_name="bruteforce_then_success",
                    environment="prod",
                    identity_id=identity.id,
                )
            )

    @staticmethod
    async def _rule_beaconing_basic(db: AsyncSession):
        """
        Basic beaconing heuristic over flow events:
        same asset talking to same dst_ip:dst_port with high repetitive count.
        """
        window = datetime.now(timezone.utc) - timedelta(minutes=20)
        flow_events = (
            await db.execute(
                select(Event)
                .where(
                    Event.source == "flow",
                    Event.timestamp >= window,
                    Event.asset_id.isnot(None),
                )
                .order_by(Event.timestamp.asc())
                .limit(5000)
            )
        ).scalars().all()

        grouped: dict[tuple[int, str, int], list[Event]] = {}
        for event in flow_events:
            raw = event.raw_data if isinstance(event.raw_data, dict) else {}
            dst_ip = str(raw.get("dst_ip") or "").strip()
            dst_port = raw.get("dst_port")
            if not dst_ip:
                continue
            try:
                dst_port_i = int(dst_port or 0)
            except Exception:
                dst_port_i = 0
            key = (int(event.asset_id), dst_ip, dst_port_i)
            grouped.setdefault(key, []).append(event)

        for (asset_id, dst_ip, dst_port), events in grouped.items():
            if len(events) < 12:
                continue
            minute_buckets = {
                int((e.timestamp.replace(tzinfo=timezone.utc).timestamp() // 60))
                for e in events
                if e.timestamp is not None
            }
            if len(minute_buckets) < 6:
                continue

            if await AlertService._has_open_alert(
                db,
                rule_name="beaconing_basic",
                asset_id=asset_id,
                title=f"Beaconing Suspeito: asset={asset_id} dst={dst_ip}:{dst_port}",
                environment="prod",
            ):
                continue

            db.add(
                Alert(
                    title=f"Beaconing Suspeito: asset={asset_id} dst={dst_ip}:{dst_port}",
                    severity="medium",
                    description=f"Padrão repetitivo detectado ({len(events)} fluxos em 20 min).",
                    rule_name="beaconing_basic",
                    environment="prod",
                    asset_id=asset_id,
                )
            )

    @staticmethod
    async def _rule_ioc_communication(db: AsyncSession):
        """
        IOC communication from Suricata/NSM alerts.
        """
        window = datetime.now(timezone.utc) - timedelta(minutes=30)
        suspicious = (
            await db.execute(
                select(Event)
                .where(
                    Event.timestamp >= window,
                    or_(
                        Event.event_type == "ioc_communication",
                        and_(Event.source == "suricata", Event.severity.in_(["high", "critical", "medium"])),
                    ),
                )
                .order_by(Event.timestamp.desc())
                .limit(1000)
            )
        ).scalars().all()

        for event in suspicious:
            raw = event.raw_data if isinstance(event.raw_data, dict) else {}
            dst_ip = raw.get("dst_ip")
            environment = str(raw.get("environment") or "prod").strip().lower() or "prod"
            title = f"Comunicação com IOC: {dst_ip or 'destino suspeito'}"
            if await AlertService._has_open_alert(
                db,
                rule_name="ioc_communication",
                identity_id=event.identity_id,
                asset_id=event.asset_id,
                title=title,
                environment=environment,
            ):
                continue
            db.add(
                Alert(
                    title=title,
                    severity="high",
                    description=event.details or "Evento Suricata/Intel classificado como comunicação suspeita.",
                    rule_name="ioc_communication",
                    environment=environment,
                    identity_id=event.identity_id,
                    asset_id=event.asset_id,
                )
            )

    @staticmethod
    async def _rule_endpoint_heartbeat_lost(db: AsyncSession):
        """
        Endpoint telemetry source stopped sending heartbeat.
        """
        stale_cutoff = datetime.now(timezone.utc) - timedelta(minutes=45)
        stale_sources = (
            await db.execute(
                select(TelemetrySourceHeartbeat).where(
                    TelemetrySourceHeartbeat.source_type == "endpoint",
                    TelemetrySourceHeartbeat.last_seen < stale_cutoff,
                )
            )
        ).scalars().all()

        for source in stale_sources:
            metadata = source.metadata_json if isinstance(source.metadata_json, dict) else {}
            asset_key = str(metadata.get("asset_key") or "").strip().lower()
            environment = str(metadata.get("environment") or "prod").strip().lower() or "prod"
            asset = None
            if asset_key:
                asset = (
                    await db.execute(
                        select(Asset).where(
                            or_(
                                func.lower(func.trim(Asset.name)) == asset_key,
                                func.lower(func.trim(Asset.hostname)) == asset_key,
                            )
                        ).limit(1)
                    )
                ).scalar_one_or_none()

            title = f"Endpoint sem telemetria: {source.sensor_id}"
            if await AlertService._has_open_alert(
                db,
                rule_name="endpoint_heartbeat_lost",
                asset_id=(asset.id if asset else None),
                title=title,
                environment=environment,
            ):
                continue

            db.add(
                Alert(
                    title=title,
                    severity="medium",
                    description=f"Sem heartbeat de endpoint desde {source.last_seen.isoformat() if source.last_seen else 'N/A'}.",
                    rule_name="endpoint_heartbeat_lost",
                    environment=environment,
                    asset_id=(asset.id if asset else None),
                )
            )

    @staticmethod
    async def _rule_telemetry_clock_skew(db: AsyncSession):
        """
        Create and auto-resolve skew incidents based on telemetry source heartbeats.
        Sources with skew above tolerance are blocked in operational KPI and tracked here.
        """
        from app.services.telemetry_service import TelemetryObservabilityService

        rows = (
            await db.execute(
                select(TelemetrySourceHeartbeat).order_by(TelemetrySourceHeartbeat.last_seen.desc().nullslast())
            )
        ).scalars().all()

        for source in rows:
            # Copy metadata to guarantee SQLAlchemy JSON change tracking on reassignment.
            metadata = dict(source.metadata_json) if isinstance(source.metadata_json, dict) else {}
            environment = str(metadata.get("environment") or "prod").strip().lower() or "prod"
            raw_status, _, skew_seconds, quality_status = TelemetryObservabilityService.classify_source(
                source.last_seen,
                last_event_time=source.last_event_time,
                metadata=metadata,
            )

            source_type = str(source.source_type or "unknown")
            sensor_id = str(source.sensor_id or "unknown")
            title = f"Telemetry Clock Skew: {source_type}:{sensor_id}"
            open_alert = (
                await db.execute(
                    select(Alert).where(
                        Alert.rule_name == AlertService.CLOCK_SKEW_RULE_NAME,
                        Alert.title == title,
                        Alert.is_resolved.is_(False),
                        func.coalesce(Alert.environment, "prod") == environment,
                    )
                )
            ).scalar_one_or_none()

            if quality_status == "clock_skew":
                metadata["clock_skew_stable_cycles"] = 0
                metadata["clock_skew_last_seconds"] = float(skew_seconds or 0.0)
                metadata["clock_skew_last_raw_status"] = raw_status
                source.metadata_json = metadata
                if open_alert is None:
                    db.add(
                        Alert(
                            title=title,
                            severity="high",
                            description=(
                                f"Fonte {source_type}/{sensor_id} com desvio de relógio "
                                f"acima da tolerância ({int(settings.TELEMETRY_CLOCK_SKEW_TOLERANCE_SECONDS)}s). "
                                f"skew={round(float(skew_seconds or 0.0), 1)}s."
                            ),
                            rule_name=AlertService.CLOCK_SKEW_RULE_NAME,
                            environment=environment,
                        )
                    )
                continue

            if open_alert is None:
                continue

            stable_cycles = int(metadata.get("clock_skew_stable_cycles") or 0) + 1
            metadata["clock_skew_stable_cycles"] = stable_cycles
            metadata["clock_skew_last_seconds"] = float(skew_seconds or 0.0)
            metadata["clock_skew_last_raw_status"] = raw_status
            source.metadata_json = metadata
            if stable_cycles >= max(1, int(settings.TELEMETRY_CLOCK_SKEW_AUTORECOVERY_CYCLES)):
                open_alert.is_resolved = True
                open_alert.resolved_at = datetime.now(timezone.utc)

    @staticmethod
    async def resolve_alert(db: AsyncSession, alert_id: int) -> bool:
        alert = (await db.execute(
            select(Alert).where(Alert.id == alert_id)
        )).scalar_one_or_none()
        if not alert:
            return False
        alert.is_resolved = True
        alert.resolved_at = datetime.now(timezone.utc)
        await db.commit()
        return True
