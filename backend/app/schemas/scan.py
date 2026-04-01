from pydantic import BaseModel, Field
from typing import Optional, Dict, List
from datetime import datetime


class ScanJobCreate(BaseModel):
    target: str
    target_type: str = "subnet"       # subnet | ip_list | range
    profile: str = "standard"          # quick | standard | deep
    threads: int = 10
    credential_ids: List[int] = Field(default_factory=list)
    config: Dict = Field(default_factory=dict)                  # extra params (timeout, discovery_ports, etc)


class ScanJobOut(BaseModel):
    model_config = {"from_attributes": True}
    id: int
    target: str
    target_type: Optional[str] = None
    profile: Optional[str] = None
    status: str
    threads: int = 10
    total_hosts: int = 0
    scanned_hosts: int = 0
    alive_hosts: int = 0
    hosts_success: int = 0
    hosts_denied: int = 0
    monitors_found: int = 0
    progress: float = 0.0
    arq_job_id: Optional[str] = None
    error_message: Optional[str] = None
    created_at: Optional[datetime] = None
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None


class CredentialCreate(BaseModel):
    label: Optional[str] = None
    username: str
    password: str
    domain: Optional[str] = None
    cred_type: str = "windows"
    subnet_mapping: Optional[str] = None


class CredentialOut(BaseModel):
    model_config = {"from_attributes": True}
    id: int
    label: Optional[str] = None
    username: str
    domain: Optional[str] = None
    cred_type: str
    created_at: Optional[datetime] = None


class OperationalHealthSummary(BaseModel):
    healthy_sources: int = 0
    stale_sources: int = 0
    offline_sources: int = 0
    last_ingest_at: Optional[datetime] = None


class DashboardStats(BaseModel):
    total_assets: int = 0
    online_assets: int = 0
    online_assets_30m: int = 0
    assets_with_signal_24h: int = 0
    glpi_assets: int = 0
    non_glpi_assets: int = 0
    excluded_synthetic_assets: int = 0
    assets_without_ip: int = 0
    total_monitors: int = 0
    monitored_assets: int = 0
    glpi_monitors: int = 0
    observed_assets_total: int = 0
    observed_assets_24h: int = 0
    asset_observations_total: int = 0
    asset_observations_24h: int = 0
    known_collectors: int = 0
    collectors_with_signal_24h: int = 0
    collectors_without_signal_24h: int = 0
    legacy_collectors_hidden: int = 0
    scan_jobs_24h: int = 0
    scan_alive_hosts_24h: int = 0
    scan_new_assets_24h: int = 0
    total_identities: int = 0
    active_identities: int = 0
    total_alerts: int = 0
    identity_coverage_pct: float = 0.0
    asset_coverage_pct: float = 0.0
    identity_ad_coverage_pct: float = 0.0
    linked_tickets_pct: float = 0.0
    ad_sync_status: str = "missing"
    ad_sync_mode: str = "manual-run"
    ad_last_sync_at: Optional[datetime] = None
    ad_sync_age_minutes: Optional[int] = None
    last_observation_at: Optional[datetime] = None
    environment_scope: str = "prod"
    inventory_scope: str = "global"
    operational_scope: str = "prod"
    online_window_minutes: int = 30
    last_data_refresh_at: Optional[datetime] = None
    operational_health: OperationalHealthSummary = OperationalHealthSummary()
    manufacturers: Dict[str, int] = {}
    subnets: Dict[str, int] = {}
    recent_scans: List[ScanJobOut] = []


class MetricsSummary(BaseModel):
    identities: dict = {}
    assets: dict = {}
    coverage_pct: dict = {}
