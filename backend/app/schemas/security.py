from pydantic import BaseModel, ConfigDict, Field
from typing import Optional, Literal, List
from datetime import datetime


class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    severity: str
    title: str
    description: Optional[str] = None
    created_at: Optional[datetime] = None
    is_resolved: bool = False
    environment: Optional[str] = "prod"
    identity_id: Optional[int] = None
    asset_id: Optional[int] = None
    identity_tenant: Optional[str] = None
    asset_tenant: Optional[str] = None
    username: Optional[str] = None
    display_name: Optional[str] = None
    asset_name: Optional[str] = None
    online_status: Optional[Literal["online", "offline", "no_telemetry"]] = None
    last_telemetry_at: Optional[datetime] = None
    source_type: Optional[str] = None
    sensor_id: Optional[str] = None
    evidence_refs: List[int] = Field(default_factory=list)


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    timestamp: Optional[datetime] = None
    event_type: str
    object_id: Optional[str] = None
    source: Optional[str] = None
    severity: Optional[str] = None
    details: Optional[str] = None
