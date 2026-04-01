from pydantic import BaseModel, ConfigDict
from typing import Optional, List, Any, Literal
from datetime import datetime


class AssetSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    ip: Optional[str] = None
    hostname: Optional[str] = None
    name: Optional[str] = None
    os_name: Optional[str] = None
    device_type: Optional[str] = None
    is_online: bool = False
    online_status: Literal["online", "offline", "no_telemetry"] = "no_telemetry"
    last_telemetry_at: Optional[datetime] = None
    subnet: Optional[str] = None
    manufacturer: Optional[str] = None
    last_seen: Optional[datetime] = None
    fingerprint_status: Optional[str] = None
    category: Optional[str] = None
    subcategory: Optional[str] = None
    asset_profile: Optional[str] = None
    criticality: Optional[str] = None
    classification_confidence: Optional[float] = None
    source_coverage: Optional[dict[str, Any]] = None


class AssetOut(AssetSummary):
    serial: Optional[str] = None
    bios_serial: Optional[str] = None
    mac_address: Optional[str] = None
    model: Optional[str] = None
    cpu: Optional[str] = None
    ram_gb: Optional[float] = None
    storage_total: Optional[int] = None
    storage_free: Optional[int] = None
    has_antivirus: bool = False
    antivirus_name: Optional[str] = None
    antivirus_is_active: bool = False
    glpi_id: Optional[int] = None
    glpi_user: Optional[str] = None
    contact: Optional[str] = None
    discovery_method: Optional[str] = None
    first_seen: Optional[datetime] = None
    fingerprint: Optional[dict[str, Any]] = None


class AssetCreate(BaseModel):
    ip: Optional[str] = None
    hostname: Optional[str] = None
    name: Optional[str] = None
    mac_address: Optional[str] = None
    device_type: Optional[str] = "unknown"
    subnet: Optional[str] = None


class AssetUpdate(BaseModel):
    hostname: Optional[str] = None
    name: Optional[str] = None
    device_type: Optional[str] = None
    os_name: Optional[str] = None
    manufacturer: Optional[str] = None
    model: Optional[str] = None


class InferenceItem(BaseModel):
    severity: str
    label: str
    detail: str


class NetworkDetail(BaseModel):
    ip_address: Optional[str] = None
    port_name: Optional[str] = None
    mac_address: Optional[str] = None


class SessionItem(BaseModel):
    discovery_method: Optional[str] = None
    last_seen: Optional[datetime] = None
    first_seen: Optional[datetime] = None
    username: Optional[str] = None
    display_name: Optional[str] = None


class AlertBrief(BaseModel):
    title: Optional[str] = None
    severity: Optional[str] = None
    description: Optional[str] = None
    created_at: Optional[datetime] = None
    username: Optional[str] = None


class AssetFullProfile(BaseModel):
    asset: AssetOut
    network: List[NetworkDetail] = []
    sessions: List[SessionItem] = []
    alerts: List[AlertBrief] = []
    inferences: List[InferenceItem] = []


class AssetListResponse(BaseModel):
    items: List[AssetSummary]
    total: int
    limit: int
    offset: int
