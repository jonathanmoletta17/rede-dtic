from fastapi import APIRouter, Depends, Query
from datetime import datetime, timedelta, timezone
from typing import Literal
from sqlalchemy import select, func, or_
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.models.asset import Asset
from app.models.correlation import Correlation
from app.models.security import Alert
from app.models.scan import ScanJob
from app.schemas.scan import DashboardStats, ScanJobOut
from app.services.asset_online_status_service import AssetOnlineStatusService
from app.services.identity_canonical_service import IdentityCanonicalService
from app.services.product_scope_service import ProductQualityService, ProductScopeService
from app.services.telemetry_service import TelemetryObservabilityService
from app.config import settings

router = APIRouter()


@router.get("", response_model=DashboardStats)
async def get_dashboard(
    environment: Literal["prod", "lab", "all"] = Query("prod"),
    db: AsyncSession = Depends(get_db),
):
    _ = environment
    operational_environment = "prod"
    asset_filters = ProductScopeService.product_asset_filters(Asset)
    quality_summary = await ProductQualityService.get_data_quality_summary(db)
    inventory_summary = await ProductScopeService.get_inventory_composition_summary(db)
    online_assets_30m = await AssetOnlineStatusService.count_online_assets(
        db,
        environment=operational_environment,
    )
    coverage_report = await TelemetryObservabilityService.get_coverage_report(
        db,
        hours=24,
        environment=operational_environment,
    )
    operational_health = await TelemetryObservabilityService.get_operational_health_summary(
        db,
        environment=operational_environment,
        view="operational",
    )
    discovery_summary = await TelemetryObservabilityService.get_discovery_summary(
        db,
        hours=24,
        environment=operational_environment,
    )
    total_assets = int(inventory_summary.get("total_assets", 0))
    total_identities, active_identities = await IdentityCanonicalService.get_canonical_counts(db)
    alert_filters = [Alert.is_resolved == False]
    alert_filters.append(or_(Alert.environment == operational_environment, Alert.environment.is_(None)))
    total_alerts = (await db.execute(select(func.count(Alert.id)).where(*alert_filters))).scalar() or 0

    # Coverage
    correlated_identities = await IdentityCanonicalService.get_correlated_active_canonical_count(db)
    correlated_assets = (
        await db.execute(
            select(func.count(Correlation.asset_id.distinct()))
            .join(Asset, Asset.id == Correlation.asset_id)
            .where(*asset_filters)
        )
    ).scalar() or 0
    id_coverage = round((correlated_identities / active_identities * 100) if active_identities > 0 else 0, 1)
    asset_coverage = round((correlated_assets / total_assets * 100) if total_assets > 0 else 0, 1)

    # Manufacturers
    mfr_rows = (await db.execute(
        select(Asset.manufacturer, func.count(Asset.id))
        .where(Asset.manufacturer.isnot(None))
        .where(*asset_filters)
        .group_by(Asset.manufacturer)
    )).all()
    manufacturers = {row[0]: row[1] for row in mfr_rows if row[0]}

    # Subnets
    subnet_rows = (await db.execute(
        select(Asset.subnet, func.count(Asset.id))
        .where(Asset.subnet.isnot(None))
        .where(*asset_filters)
        .group_by(Asset.subnet)
    )).all()
    subnets = {row[0]: row[1] for row in subnet_rows if row[0]}

    # Recent scans
    scan_since = datetime.now(timezone.utc) - timedelta(hours=24)
    scan_summary_row = (
        await db.execute(
            select(
                func.count(ScanJob.id),
                func.coalesce(func.sum(ScanJob.alive_hosts), 0),
            ).where(
                ScanJob.created_at >= scan_since,
                ScanJob.status == "completed",
            )
        )
    ).one()
    scan_jobs_24h = int(scan_summary_row[0] or 0)
    scan_alive_hosts_24h = int(scan_summary_row[1] or 0)
    scan_new_assets_24h = (
        await db.execute(
            select(func.count(Asset.id)).where(
                *asset_filters,
                func.lower(func.coalesce(Asset.source, "")) == "network_scan",
                Asset.first_seen >= scan_since,
            )
        )
    ).scalar() or 0

    scan_rows = (await db.execute(
        select(ScanJob).order_by(ScanJob.created_at.desc()).limit(5)
    )).scalars().all()
    recent_scans = [
        ScanJobOut.model_validate(s)
        for s in scan_rows
        if any(
            int(getattr(s, field, 0) or 0) > 0
            for field in ("total_hosts", "scanned_hosts", "alive_hosts")
        )
    ]

    return DashboardStats(
        total_assets=total_assets,
        online_assets=online_assets_30m,
        online_assets_30m=online_assets_30m,
        assets_with_signal_24h=int(coverage_report.get("assets_with_signal_24h", 0)),
        glpi_assets=int(inventory_summary.get("glpi_assets", 0)),
        non_glpi_assets=int(inventory_summary.get("non_glpi_assets", 0)),
        excluded_synthetic_assets=int(quality_summary.get("synthetic_assets_excluded", 0)),
        assets_without_ip=int(quality_summary.get("assets_without_ip", 0)),
        total_monitors=int(inventory_summary.get("total_monitors", 0)),
        monitored_assets=int(inventory_summary.get("monitored_assets", 0)),
        glpi_monitors=int(inventory_summary.get("glpi_monitors", 0)),
        observed_assets_total=int(discovery_summary.get("observed_assets_total", 0)),
        observed_assets_24h=int(discovery_summary.get("observed_assets_24h", 0)),
        asset_observations_total=int(discovery_summary.get("asset_observations_total", 0)),
        asset_observations_24h=int(discovery_summary.get("asset_observations_24h", 0)),
        known_collectors=int(discovery_summary.get("known_collectors", 0)),
        collectors_with_signal_24h=int(discovery_summary.get("collectors_with_signal_24h", 0)),
        collectors_without_signal_24h=int(discovery_summary.get("collectors_without_signal_24h", 0)),
        legacy_collectors_hidden=int(discovery_summary.get("legacy_collectors_hidden", 0)),
        scan_jobs_24h=scan_jobs_24h,
        scan_alive_hosts_24h=scan_alive_hosts_24h,
        scan_new_assets_24h=int(scan_new_assets_24h),
        total_identities=total_identities,
        active_identities=active_identities,
        total_alerts=total_alerts,
        identity_coverage_pct=id_coverage,
        asset_coverage_pct=asset_coverage,
        identity_ad_coverage_pct=float(quality_summary.get("identity_ad_coverage_pct", 0.0)),
        linked_tickets_pct=float(quality_summary.get("linked_tickets_pct", 0.0)),
        ad_sync_status=str(quality_summary.get("ad_sync_status", "missing")),
        ad_sync_mode=str(quality_summary.get("ad_sync_mode", "manual-run")),
        ad_last_sync_at=quality_summary.get("ad_last_sync_at"),
        ad_sync_age_minutes=quality_summary.get("ad_sync_age_minutes"),
        last_observation_at=discovery_summary.get("last_observation_at"),
        environment_scope=operational_environment,
        inventory_scope="global",
        operational_scope=operational_environment,
        online_window_minutes=settings.TELEMETRY_ONLINE_WINDOW_MINUTES,
        last_data_refresh_at=datetime.now(timezone.utc),
        operational_health=operational_health,
        manufacturers=manufacturers,
        subnets=subnets,
        recent_scans=recent_scans,
    )
