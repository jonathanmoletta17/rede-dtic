from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field


class TelemetryPipelineMetricItem(BaseModel):
    pipeline_name: str
    source_type: Literal["flow", "dhcp", "dns", "zeek", "suricata", "endpoint", "snmp", "wazuh", "sysmon", "control_plane"]
    index_pattern: str
    last_ingest_at: Optional[datetime] = None
    last_cursor_at: Optional[datetime] = None
    lag_seconds: Optional[float] = None
    read: int = 0
    parsed: int = 0
    dropped: int = 0
    error: int = 0
    total_created: int = 0
    total_duplicates: int = 0
    last_batch_read: int = 0
    last_batch_parsed: int = 0
    last_batch_dropped: int = 0
    last_batch_error: int = 0
    last_batch_created: int = 0
    last_batch_duplicates: int = 0
    last_success_at: Optional[datetime] = None
    last_error: Optional[str] = None


class TelemetrySourceStatusItem(BaseModel):
    source_type: str
    sensor_id: str
    tenant: Optional[str] = None
    site: Optional[str] = None
    segment: Optional[str] = None
    collector_id: Optional[str] = None
    first_seen: Optional[datetime] = None
    last_seen: Optional[datetime] = None
    last_event_time: Optional[datetime] = None
    events_seen: int = 0
    status: Literal["healthy", "stale", "offline"] = "offline"
    raw_status: Literal["healthy", "stale", "offline"] = "offline"
    quality_status: Literal["healthy", "stale", "offline", "clock_skew"] = "offline"
    lag_seconds: Optional[float] = None
    clock_skew_seconds: Optional[float] = None
    minutes_since_last_new_doc: Optional[float] = None
    minutes_since_last_success: Optional[float] = None
    classification_basis: Literal["payload", "sensor_map", "source_system_map", "cidr", "unknown"] = "unknown"


class TelemetryStatusResponse(BaseModel):
    opensearch_reachable: bool
    dataprepper_reachable: Optional[bool] = None
    ingest_enabled: bool
    environment_scope: Literal["prod", "lab", "all"] = "prod"
    online_window_minutes: int
    total_sources: int
    healthy_sources: int
    stale_sources: int
    offline_sources: int
    clock_skew_sources: int = 0
    skew_alert_open_count: int = 0
    legacy_hidden_count: int = 0
    view_scope: Literal["operational", "audit"] = "operational"
    status_basis: str
    kpi_basis: str
    generated_at: datetime


class TelemetrySourcesResponse(BaseModel):
    items: list[TelemetrySourceStatusItem]
    total: int
    environment_scope: Literal["prod", "lab", "all"] = "prod"
    view_scope: Literal["operational", "audit"] = "operational"
    legacy_hidden_count: int = 0
    generated_at: datetime


class TelemetryPipelineMetricsResponse(BaseModel):
    items: list[TelemetryPipelineMetricItem]
    total: int
    generated_at: datetime


class TelemetryCoverageSegmentItem(BaseModel):
    segment: str
    total_assets: int
    assets_with_signal_24h: int
    coverage_pct: float


class TelemetryCoverageGapReasonItem(BaseModel):
    reason: Literal["sem_sinal", "sem_contexto", "conflito_matching"]
    count: int


class TelemetryCoverageGapItem(BaseModel):
    segment: str
    total_assets: int
    assets_without_signal: int
    top_reasons: list[TelemetryCoverageGapReasonItem] = []


class TelemetryCoverageResponse(BaseModel):
    total_assets: int
    assets_with_signal_24h: int
    coverage_pct: float
    observed_assets_total: int = 0
    observed_assets_with_signal_24h: int = 0
    observed_only_assets: int = 0
    matching_conflicts: int = 0
    unclassified_assets: int = 0
    classified_by_cidr_count: int = 0
    classified_by_sensor_map_count: int = 0
    classified_by_source_system_count: int = 0
    environment_scope: Literal["prod", "lab", "all"] = "prod"
    by_segment: list[TelemetryCoverageSegmentItem]
    gaps: list[TelemetryCoverageGapItem] = []
    generated_at: datetime
    inventory_base: dict = Field(default_factory=dict)
    observed_base: dict = Field(default_factory=dict)
    classification: dict = Field(default_factory=dict)


class TelemetryContextMapItem(BaseModel):
    id: int
    environment: str
    tenant: Optional[str] = None
    match_type: Literal["sensor_id", "source_system", "cidr"]
    match_value: str
    site: Optional[str] = None
    segment: Optional[str] = None
    priority: int = 100
    is_active: bool = True
    notes: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class TelemetryContextMapCreate(BaseModel):
    environment: Literal["prod", "lab", "all"] = "prod"
    tenant: Optional[str] = None
    match_type: Literal["sensor_id", "source_system", "cidr"]
    match_value: str
    site: Optional[str] = None
    segment: Optional[str] = None
    priority: int = 100
    is_active: bool = True
    notes: Optional[str] = None


class TelemetryContextMapUpdate(BaseModel):
    environment: Optional[Literal["prod", "lab", "all"]] = None
    tenant: Optional[str] = None
    match_type: Optional[Literal["sensor_id", "source_system", "cidr"]] = None
    match_value: Optional[str] = None
    site: Optional[str] = None
    segment: Optional[str] = None
    priority: Optional[int] = None
    is_active: Optional[bool] = None
    notes: Optional[str] = None


class TelemetryContextMapListResponse(BaseModel):
    items: list[TelemetryContextMapItem]
    total: int
    generated_at: datetime


class TelemetryNtpIncidentItem(BaseModel):
    alert_id: int
    source_type: str
    sensor_id: str
    environment: str = "prod"
    status: Literal["open", "resolved"] = "open"
    severity: str = "high"
    title: str
    description: Optional[str] = None
    opened_at: Optional[datetime] = None
    resolved_at: Optional[datetime] = None
    duration_seconds: Optional[float] = None
    clock_skew_seconds: Optional[float] = None
    quality_status: Literal["healthy", "stale", "offline", "clock_skew"] = "offline"


class TelemetryNtpIncidentsResponse(BaseModel):
    items: list[TelemetryNtpIncidentItem]
    total: int
    open_count: int = 0
    environment_scope: Literal["prod", "lab", "all"] = "prod"
    generated_at: datetime
