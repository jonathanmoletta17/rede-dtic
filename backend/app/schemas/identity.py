from typing import Annotated, Optional, List, Any, Dict
from pydantic import BaseModel, Field, IPvAnyAddress, ConfigDict
from datetime import datetime
import re

class MacAddress(str):
    @classmethod
    def __get_pydantic_core_schema__(cls, source_type, handler):
        from pydantic_core import core_schema
        return core_schema.no_info_after_validator_function(cls.validate, core_schema.str_schema())

    @classmethod
    def validate(cls, v):
        if not v: return None
        # Return as-is, the normalization happens in the property or DB layer
        return str(v).lower()

class AssetIdentitySignals(BaseModel):
    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)
    primary_ip: Optional[IPvAnyAddress] = None
    secondary_ip: Optional[IPvAnyAddress] = None
    mac_address: Optional[MacAddress] = None
    hostname: Optional[Annotated[str, Field(max_length=255)]] = None
    fqdn: Optional[Annotated[str, Field(max_length=255)]] = None
    asset_hint: Optional[str] = None
    tenant: Optional[str] = None
    source: str = Field(default="unknown")

    @property
    def normalized_mac(self) -> Optional[str]:
        if not self.mac_address:
            return None
        return str(self.mac_address).replace(":", "")

    def get_source_trust_multiplier(self) -> float:
        trust_map = {
            "glpi": 1.0, "wmi": 0.95, "snmp": 0.90, "ad": 0.85, 
            "nmap": 0.70, "dhcp": 0.60, "flow": 0.40, "unknown": 0.50
        }
        return trust_map.get(self.source.lower(), 0.50)

class IdentityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    tenant: Optional[str] = None
    username: str
    display_name: Optional[str] = None
    email: Optional[str] = None
    dn: Optional[str] = None
    is_active: bool = True
    admin_count: int = 0
    last_logon_timestamp: Optional[int] = None
    risk_score: int = 0
    is_service_account: bool = False
    bad_pwd_count: int = 0
    logon_count: int = 0
    last_seen: Optional[datetime] = None

class IdentityMetricsItem(BaseModel):
    tenant: Optional[str] = None
    username: str
    display_name: Optional[str] = None
    dn: Optional[str] = None
    is_active: bool
    last_logon_timestamp: Optional[int] = None
    siem_last_logon_ts: Optional[int] = None
    risk_score: int
    is_service_account: bool
    bad_pwd_count: int
    siem_failed_logon_24h: int
    contexts: List[str]
    context_count: int
    primary_context: Optional[str] = None
    glpi_ids_by_context: Dict[str, Optional[int]]
    active_conflict: bool
    display_name_conflict: bool

class IdentityMetricsResponse(BaseModel):
    items: List[IdentityMetricsItem]
    total: int
    limit: int
    offset: int
