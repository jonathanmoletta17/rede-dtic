from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.schemas.telemetry import (
    TelemetryContextMapCreate,
    TelemetryContextMapItem,
    TelemetryContextMapListResponse,
    TelemetryContextMapUpdate,
    TelemetryCoverageResponse,
    TelemetryNtpIncidentItem,
    TelemetryNtpIncidentsResponse,
    TelemetryPipelineMetricItem,
    TelemetryPipelineMetricsResponse,
    TelemetrySourcesResponse,
    TelemetrySourceStatusItem,
    TelemetryStatusResponse,
)
from app.services.telemetry_service import (
    OpenSearchTelemetryClient,
    TelemetryObservabilityService,
)
from app.services.observation_context_service import ObservationContextService

router = APIRouter()


@router.get("/status", response_model=TelemetryStatusResponse)
async def telemetry_status(
    environment: Literal["prod", "lab", "all"] = Query("prod"),
    view: Literal["operational", "audit"] = Query("operational"),
    db: AsyncSession = Depends(get_db),
):
    opensearch_reachable = await OpenSearchTelemetryClient().ping()
    dataprepper_reachable = await TelemetryObservabilityService.check_dataprepper()
    snapshots = await TelemetryObservabilityService.get_source_snapshots(
        db,
        environment=environment,
        view=view,
    )
    sources = snapshots["items"]

    healthy = 0
    stale = 0
    offline = 0
    for source in sources:
        status = source["quality_status"] if view == "operational" else source["status"]
        if status == "healthy":
            healthy += 1
        elif status == "stale":
            stale += 1
        elif status == "offline":
            offline += 1

    skew_alert_open_count = await TelemetryObservabilityService.get_open_clock_skew_alert_count(
        db,
        environment=environment,
    )

    return TelemetryStatusResponse(
        opensearch_reachable=opensearch_reachable,
        dataprepper_reachable=dataprepper_reachable,
        ingest_enabled=settings.TELEMETRY_INGEST_ENABLED,
        environment_scope=environment,
        online_window_minutes=settings.TELEMETRY_ONLINE_WINDOW_MINUTES,
        total_sources=len(sources),
        healthy_sources=healthy,
        stale_sources=stale,
        offline_sources=offline,
        clock_skew_sources=int(snapshots["clock_skew_sources"]),
        skew_alert_open_count=skew_alert_open_count,
        legacy_hidden_count=int(snapshots["legacy_hidden_count"]),
        view_scope=view,
        status_basis=(
            f"heartbeat_last_seen_windows: healthy<= {settings.TELEMETRY_ONLINE_WINDOW_MINUTES}m, "
            f"stale<= {settings.TELEMETRY_ONLINE_WINDOW_MINUTES * 3}m, offline> {settings.TELEMETRY_ONLINE_WINDOW_MINUTES * 3}m; "
            f"clock_skew_tolerance={settings.TELEMETRY_CLOCK_SKEW_TOLERANCE_SECONDS}s"
        ),
        kpi_basis=(
            "online_assets_30m=asset_online_status(last_telemetry_at<=30m); "
            "coverage_24h=assets_with_signal_24h/total_assets; "
            "source_quality=heartbeat_status+clock_skew_block"
        ),
        generated_at=datetime.now(timezone.utc),
    )


@router.get("/sources", response_model=TelemetrySourcesResponse)
async def telemetry_sources(
    environment: Literal["prod", "lab", "all"] = Query("prod"),
    view: Literal["operational", "audit"] = Query("operational"),
    db: AsyncSession = Depends(get_db),
):
    snapshots = await TelemetryObservabilityService.get_source_snapshots(
        db,
        environment=environment,
        view=view,
    )
    items: list[TelemetrySourceStatusItem] = []
    for snapshot in snapshots["items"]:
        row = snapshot["row"]
        items.append(
            TelemetrySourceStatusItem(
                source_type=row.source_type,
                sensor_id=row.sensor_id,
                tenant=row.tenant,
                site=row.site,
                segment=row.segment,
                collector_id=row.collector_id,
                first_seen=row.first_seen,
                last_seen=row.last_seen,
                last_event_time=row.last_event_time,
                events_seen=int(row.events_seen or 0),
                status=snapshot["status"],
                raw_status=snapshot["raw_status"],
                quality_status=snapshot["quality_status"],
                lag_seconds=snapshot["lag_seconds"],
                clock_skew_seconds=snapshot["clock_skew_seconds"],
                minutes_since_last_new_doc=snapshot["minutes_since_last_new_doc"],
                minutes_since_last_success=snapshot["minutes_since_last_success"],
                classification_basis=snapshot["classification_basis"],
            )
        )
    return TelemetrySourcesResponse(
        items=items,
        total=len(items),
        environment_scope=environment,
        view_scope=view,
        legacy_hidden_count=int(snapshots["legacy_hidden_count"]),
        generated_at=datetime.now(timezone.utc),
    )


@router.get("/pipeline-metrics", response_model=TelemetryPipelineMetricsResponse)
async def telemetry_pipeline_metrics(db: AsyncSession = Depends(get_db)):
    rows = await TelemetryObservabilityService.get_pipeline_metrics(db)
    items = [
        TelemetryPipelineMetricItem(
            pipeline_name=row.pipeline_name,
            source_type=row.source_type,  # type: ignore[arg-type]
            index_pattern=row.index_pattern,
            last_ingest_at=row.last_ingest_at,
            last_cursor_at=row.last_cursor_at,
            lag_seconds=row.lag_seconds,
            read=int(row.total_read or 0),
            parsed=int(row.total_parsed or 0),
            dropped=int(row.total_dropped or 0),
            error=int(row.total_error or 0),
            total_created=int(row.total_created or 0),
            total_duplicates=int(row.total_duplicates or 0),
            last_batch_read=int(row.last_batch_read or 0),
            last_batch_parsed=int(row.last_batch_parsed or 0),
            last_batch_dropped=int(row.last_batch_dropped or 0),
            last_batch_error=int(row.last_batch_error or 0),
            last_batch_created=int(row.last_batch_created or 0),
            last_batch_duplicates=int(row.last_batch_duplicates or 0),
            last_success_at=row.last_success_at,
            last_error=row.last_error,
        )
        for row in rows
    ]
    return TelemetryPipelineMetricsResponse(
        items=items,
        total=len(items),
        generated_at=datetime.now(timezone.utc),
    )


@router.get("/coverage", response_model=TelemetryCoverageResponse)
async def telemetry_coverage(
    environment: Literal["prod", "lab", "all"] = Query("prod"),
    db: AsyncSession = Depends(get_db),
):
    report = await TelemetryObservabilityService.get_coverage_report(db, hours=24, environment=environment)
    report["environment_scope"] = environment
    return TelemetryCoverageResponse(**report)


@router.get("/ntp-incidents", response_model=TelemetryNtpIncidentsResponse)
async def telemetry_ntp_incidents(
    environment: Literal["prod", "lab", "all"] = Query("prod"),
    include_resolved: bool = Query(True),
    limit: int = Query(200, ge=1, le=1000),
    db: AsyncSession = Depends(get_db),
):
    incidents = await TelemetryObservabilityService.list_ntp_incidents(
        db,
        environment=environment,
        include_resolved=include_resolved,
        limit=limit,
    )
    items = [TelemetryNtpIncidentItem(**item) for item in incidents]
    open_count = len([item for item in items if item.status == "open"])
    return TelemetryNtpIncidentsResponse(
        items=items,
        total=len(items),
        open_count=open_count,
        environment_scope=environment,
        generated_at=datetime.now(timezone.utc),
    )


@router.get("/context-map", response_model=TelemetryContextMapListResponse)
async def telemetry_context_map(
    environment: Literal["prod", "lab", "all"] | None = Query(None),
    include_inactive: bool = Query(False),
    db: AsyncSession = Depends(get_db),
):
    rules = await ObservationContextService.list_rules(
        db,
        environment=environment,
        include_inactive=include_inactive,
    )
    items = [
        TelemetryContextMapItem(
            id=int(rule.id),
            environment=str(rule.environment),
            tenant=rule.tenant,
            match_type=rule.match_type,  # type: ignore[arg-type]
            match_value=rule.match_value,
            site=rule.site,
            segment=rule.segment,
            priority=int(rule.priority or 100),
            is_active=bool(rule.is_active),
            notes=rule.notes,
            created_at=rule.created_at,
            updated_at=rule.updated_at,
        )
        for rule in rules
    ]
    return TelemetryContextMapListResponse(
        items=items,
        total=len(items),
        generated_at=datetime.now(timezone.utc),
    )


@router.post("/context-map", response_model=TelemetryContextMapItem)
async def create_telemetry_context_map(
    payload: TelemetryContextMapCreate,
    db: AsyncSession = Depends(get_db),
):
    rule = await ObservationContextService.create_rule(
        db,
        environment=payload.environment,
        tenant=payload.tenant,
        match_type=payload.match_type,
        match_value=payload.match_value,
        site=payload.site,
        segment=payload.segment,
        priority=payload.priority,
        is_active=payload.is_active,
        notes=payload.notes,
    )
    return TelemetryContextMapItem(
        id=int(rule.id),
        environment=str(rule.environment),
        tenant=rule.tenant,
        match_type=rule.match_type,  # type: ignore[arg-type]
        match_value=rule.match_value,
        site=rule.site,
        segment=rule.segment,
        priority=int(rule.priority or 100),
        is_active=bool(rule.is_active),
        notes=rule.notes,
        created_at=rule.created_at,
        updated_at=rule.updated_at,
    )


@router.put("/context-map/{rule_id}", response_model=TelemetryContextMapItem)
async def update_telemetry_context_map(
    rule_id: int,
    payload: TelemetryContextMapUpdate,
    db: AsyncSession = Depends(get_db),
):
    rule = await ObservationContextService.update_rule(
        db,
        rule_id,
        environment=payload.environment,
        tenant=payload.tenant,
        match_type=payload.match_type,
        match_value=payload.match_value,
        site=payload.site,
        segment=payload.segment,
        priority=payload.priority,
        is_active=payload.is_active,
        notes=payload.notes,
    )
    if rule is None:
        raise HTTPException(status_code=404, detail="Context map rule not found")
    return TelemetryContextMapItem(
        id=int(rule.id),
        environment=str(rule.environment),
        tenant=rule.tenant,
        match_type=rule.match_type,  # type: ignore[arg-type]
        match_value=rule.match_value,
        site=rule.site,
        segment=rule.segment,
        priority=int(rule.priority or 100),
        is_active=bool(rule.is_active),
        notes=rule.notes,
        created_at=rule.created_at,
        updated_at=rule.updated_at,
    )


@router.delete("/context-map/{rule_id}", response_model=dict)
async def delete_telemetry_context_map(
    rule_id: int,
    db: AsyncSession = Depends(get_db),
):
    deleted = await ObservationContextService.deactivate_rule(db, rule_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Context map rule not found")
    return {"status": "ok", "id": rule_id, "is_active": False}
