from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

from sqlalchemy import func, select, union_all, literal
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.asset import Asset
from app.models.correlation import ObservedSession
from app.models.observation import AssetObservation
from app.models.scan import ScanResult
from app.models.security import Event
from app.services.product_scope_service import ProductScopeService


ONLINE_WINDOW_MINUTES = 30


class AssetOnlineStatusService:
    @staticmethod
    def _environment_filters(environment: str) -> tuple[str | None, str | None]:
        if environment in {"prod", "lab"}:
            return environment, environment
        return None, None

    @staticmethod
    def _to_utc(dt: datetime | None) -> datetime | None:
        if dt is None:
            return None
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)

    @staticmethod
    def _max_dt(current: datetime | None, candidate: datetime | None) -> datetime | None:
        if current is None:
            return candidate
        if candidate is None:
            return current
        c1 = AssetOnlineStatusService._to_utc(current)
        c2 = AssetOnlineStatusService._to_utc(candidate)
        if c1 is None:
            return candidate
        if c2 is None:
            return current
        return candidate if c2 > c1 else current

    @staticmethod
    def get_online_status(last_telemetry_at: datetime | None, now: datetime | None = None) -> str:
        if last_telemetry_at is None:
            return "no_telemetry"

        now_utc = AssetOnlineStatusService._to_utc(now) or datetime.now(timezone.utc)
        telemetry_utc = AssetOnlineStatusService._to_utc(last_telemetry_at)
        if telemetry_utc is None:
            return "no_telemetry"

        if now_utc - telemetry_utc <= timedelta(minutes=ONLINE_WINDOW_MINUTES):
            return "online"
        return "offline"

    @staticmethod
    async def get_last_telemetry_by_asset_id(
        db: AsyncSession,
        asset_ids: Iterable[int],
        *,
        environment: str = "prod",
    ) -> dict[int, datetime | None]:
        ids = [int(aid) for aid in asset_ids if aid is not None]
        if not ids:
            return {}

        telemetry: dict[int, datetime | None] = {aid: None for aid in ids}

        event_environment_filter, observation_environment_filter = (
            AssetOnlineStatusService._environment_filters(environment)
        )

        if environment in {"prod", "all"}:
            asset_hunter_rows = (
                await db.execute(
                    select(Asset.id, Asset.last_seen).where(
                        Asset.id.in_(ids),
                        Asset.source == "asset_hunter_webhook",
                        Asset.last_seen.isnot(None),
                    )
                )
            ).all()
            for asset_id, last_seen in asset_hunter_rows:
                telemetry[int(asset_id)] = AssetOnlineStatusService._max_dt(telemetry.get(int(asset_id)), last_seen)

        observed_rows = (
            await db.execute(
                select(ObservedSession.asset_id, func.max(ObservedSession.last_seen))
                .where(ObservedSession.asset_id.in_(ids))
                .group_by(ObservedSession.asset_id)
            )
        ).all()
        for asset_id, last_seen in observed_rows:
            if asset_id is None:
                continue
            telemetry[int(asset_id)] = AssetOnlineStatusService._max_dt(telemetry.get(int(asset_id)), last_seen)

        scan_rows = (
            await db.execute(
                select(ScanResult.asset_id, func.max(ScanResult.created_at))
                .where(
                    ScanResult.asset_id.in_(ids),
                    ScanResult.status.in_(["alive", "success"]),
                )
                .group_by(ScanResult.asset_id)
            )
        ).all()
        for asset_id, created_at in scan_rows:
            if asset_id is None:
                continue
            telemetry[int(asset_id)] = AssetOnlineStatusService._max_dt(telemetry.get(int(asset_id)), created_at)

        telemetry_event_rows = (
            await db.execute(
                select(Event.asset_id, func.max(Event.timestamp))
                .where(
                    Event.asset_id.in_(ids),
                    Event.source.in_(["flow", "zeek", "suricata", "endpoint"]),
                    *(
                        [func.coalesce(Event.raw_data["environment"].astext, "prod") == event_environment_filter]
                        if event_environment_filter
                        else []
                    ),
                )
                .group_by(Event.asset_id)
            )
        ).all()
        for asset_id, event_ts in telemetry_event_rows:
            if asset_id is None:
                continue
            telemetry[int(asset_id)] = AssetOnlineStatusService._max_dt(telemetry.get(int(asset_id)), event_ts)

        observation_rows = (
            await db.execute(
                select(AssetObservation.asset_id, func.max(AssetObservation.observed_at))
                .where(
                    AssetObservation.asset_id.in_(ids),
                    AssetObservation.source_type.in_(["flow", "dhcp", "dns"]),
                    *(
                        [func.coalesce(AssetObservation.environment, "prod") == observation_environment_filter]
                        if observation_environment_filter
                        else []
                    ),
                )
                .group_by(AssetObservation.asset_id)
            )
        ).all()
        for asset_id, observed_at in observation_rows:
            if asset_id is None:
                continue
            telemetry[int(asset_id)] = AssetOnlineStatusService._max_dt(telemetry.get(int(asset_id)), observed_at)

        return telemetry

    @staticmethod
    def enrich_asset_payload(
        payload: dict[str, Any],
        last_telemetry_at: datetime | None,
    ) -> dict[str, Any]:
        payload["last_telemetry_at"] = last_telemetry_at
        payload["online_status"] = AssetOnlineStatusService.get_online_status(last_telemetry_at)
        return payload

    @staticmethod
    async def count_online_assets(
        db: AsyncSession,
        *,
        environment: str = "prod",
    ) -> int:
        now_utc = datetime.now(timezone.utc)
        window_start = now_utc - timedelta(minutes=ONLINE_WINDOW_MINUTES)
        event_environment_filter, observation_environment_filter = (
            AssetOnlineStatusService._environment_filters(environment)
        )

        telemetry_sources = []

        if environment in {"prod", "all"}:
            telemetry_sources.append(
                select(
                    Asset.id.label("asset_id"),
                    Asset.last_seen.label("telemetry_at"),
                ).where(
                    Asset.source == "asset_hunter_webhook",
                    Asset.last_seen.isnot(None),
                )
            )

        telemetry_sources.append(
            select(
                ObservedSession.asset_id.label("asset_id"),
                ObservedSession.last_seen.label("telemetry_at"),
            ).where(ObservedSession.asset_id.isnot(None))
        )

        telemetry_sources.append(
            select(
                ScanResult.asset_id.label("asset_id"),
                ScanResult.created_at.label("telemetry_at"),
            ).where(
                ScanResult.asset_id.isnot(None),
                ScanResult.status.in_(["alive", "success"]),
            )
        )

        telemetry_sources.append(
            select(
                Event.asset_id.label("asset_id"),
                Event.timestamp.label("telemetry_at"),
            ).where(
                Event.asset_id.isnot(None),
                Event.source.in_(["flow", "zeek", "suricata", "endpoint"]),
                *(
                    [func.coalesce(Event.raw_data["environment"].astext, "prod") == event_environment_filter]
                    if event_environment_filter
                    else []
                ),
            )
        )

        telemetry_sources.append(
            select(
                AssetObservation.asset_id.label("asset_id"),
                AssetObservation.observed_at.label("telemetry_at"),
            ).where(
                AssetObservation.asset_id.isnot(None),
                AssetObservation.source_type.in_(["flow", "dhcp", "dns"]),
                *(
                    [func.coalesce(AssetObservation.environment, "prod") == observation_environment_filter]
                    if observation_environment_filter
                    else []
                ),
            )
        )

        telemetry_union = union_all(*telemetry_sources).subquery()
        latest_per_asset = (
            select(
                telemetry_union.c.asset_id,
                func.max(telemetry_union.c.telemetry_at).label("last_telemetry_at"),
            )
            .group_by(telemetry_union.c.asset_id)
            .subquery()
        )

        product_asset_ids = select(Asset.id).where(*ProductScopeService.product_asset_filters(Asset))
        count_query = select(func.count()).select_from(latest_per_asset).where(
            latest_per_asset.c.asset_id.in_(product_asset_ids),
            latest_per_asset.c.last_telemetry_at >= literal(window_start)
        )
        return (await db.execute(count_query)).scalar() or 0
