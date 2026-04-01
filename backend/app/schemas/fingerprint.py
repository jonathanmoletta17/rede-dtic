from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class CollectionCredentialCreate(BaseModel):
    protocol: Literal["snmp", "wmi"]
    label: str
    is_active: bool = True
    priority: int = 100
    scope_type: Literal["global", "cidr", "tenant", "asset_id", "hostname_regex"] = "global"
    scope_value: Optional[str] = None
    username: Optional[str] = None
    domain: Optional[str] = None
    secret: Optional[str] = None
    secondary_secret: Optional[str] = None
    settings_json: dict[str, Any] = Field(default_factory=dict)


class CollectionCredentialOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    protocol: str
    label: str
    is_active: bool
    priority: int
    scope_type: str
    scope_value: Optional[str] = None
    username: Optional[str] = None
    domain: Optional[str] = None
    settings_json: dict[str, Any] = Field(default_factory=dict)
    has_secret: bool = False
    has_secondary_secret: bool = False
    legacy_credential_id: Optional[int] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class FingerprintCoverageResponse(BaseModel):
    total_assets: int
    fingerprinted_assets: int
    classified_assets: int
    partial_assets: int
    conflicted_assets: int
    coverage_pct: float
    snmp_assets: int
    wmi_assets: int
    glpi_agent_assets: int
    network_interfaces: int


class CollectionHealthResponse(BaseModel):
    total_states: int
    retry_due: int
    by_protocol: dict[str, dict[str, int]]
    recent_runs: list[dict[str, Any]]
