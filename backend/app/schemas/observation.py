from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


EnvironmentScope = Literal["prod", "lab"]
SourceType = Literal["flow", "dhcp", "dns", "snmp", "wazuh", "sysmon", "control_plane", "auth"]
MatchStatus = Literal["pending", "matched", "ambiguous", "rejected"]


class ObservationEnvelope(BaseModel):
    model_config = ConfigDict(extra="ignore")

    source_type: SourceType
    source_system: str = Field(..., min_length=1, max_length=100)
    source_record_uid: str | None = Field(default=None, max_length=255)

    environment: EnvironmentScope = "prod"
    tenant: str | None = Field(default=None, max_length=50)
    site: str | None = Field(default=None, max_length=100)
    segment: str | None = Field(default=None, max_length=100)

    observed_at: datetime
    collector_id: str | None = Field(default=None, max_length=255)
    sensor_id: str | None = Field(default=None, max_length=255)

    raw_ref: dict[str, Any] | None = None


class FlowObservationIn(ObservationEnvelope):
    source_type: Literal["flow"] = "flow"

    src_ip: str
    dst_ip: str
    src_port: int | None = None
    dst_port: int | None = None
    protocol: str | None = None
    transport: str | None = None
    action: str | None = None

    bytes_in: int | None = None
    bytes_out: int | None = None
    packets_in: int | None = None
    packets_out: int | None = None

    asset_hint: str | None = None
    identity_hint: str | None = None
    hostname: str | None = None
    fqdn: str | None = None
    mac_address: str | None = None
    vlan: str | None = None


class DhcpLeaseObservationIn(ObservationEnvelope):
    source_type: Literal["dhcp"] = "dhcp"

    server_ip: str | None = None
    relay_ip: str | None = None
    ip: str
    mac_address: str

    hostname: str | None = None
    fqdn: str | None = None
    dhcp_client_id: str | None = None
    vendor_class: str | None = None
    lease_state: str | None = None

    lease_start_at: datetime | None = None
    lease_end_at: datetime | None = None

    asset_hint: str | None = None


class DnsObservationIn(ObservationEnvelope):
    source_type: Literal["dns"] = "dns"

    client_ip: str | None = None
    query_name: str
    record_type: str = Field(..., min_length=1, max_length=20)
    response_ips: list[str] = Field(default_factory=list)
    canonical_name: str | None = None
    response_code: str | None = None
    ttl_seconds: int | None = None

    asset_hint: str | None = None
    hostname: str | None = None
    fqdn: str | None = None


class SnmpObservationIn(ObservationEnvelope):
    source_type: Literal["snmp"] = "snmp"

    ip: str
    mac_address: str | None = None
    sysname: str | None = None
    sysdescr: str | None = None
    sysobjectid: str | None = None
    syslocation: str | None = None

    manufacturer: str | None = None
    model: str | None = None
    serial: str | None = None
    device_type_hint: str | None = None

    interface_count: int | None = None
    mac_table_entries: int | None = None
    switch_port: str | None = None
    vlan: str | None = None

    asset_hint: str | None = None
    hostname: str | None = None
    fqdn: str | None = None


class WazuhInventoryObservationIn(ObservationEnvelope):
    source_type: Literal["wazuh"] = "wazuh"

    agent_id: str
    hostname: str | None = None
    fqdn: str | None = None
    ip_addresses: list[str] = Field(default_factory=list)
    mac_addresses: list[str] = Field(default_factory=list)

    os_name: str | None = None
    os_version: str | None = None
    manufacturer: str | None = None
    model: str | None = None
    serial: str | None = None
    bios_serial: str | None = None
    cpu: str | None = None
    ram_gb: float | None = None
    storage_total: int | None = None
    storage_free: int | None = None

    antivirus_name: str | None = None
    antivirus_status: str | None = None
    software_count: int | None = None
    last_heartbeat_at: datetime | None = None

    asset_hint: str | None = None
    identity_hint: str | None = None


class SysmonObservationIn(ObservationEnvelope):
    source_type: Literal["sysmon"] = "sysmon"

    event_id: int
    hostname: str
    fqdn: str | None = None
    username: str | None = None
    user_domain: str | None = None

    process_guid: str | None = None
    image: str | None = None
    parent_image: str | None = None
    command_line: str | None = None

    src_ip: str | None = None
    dst_ip: str | None = None
    src_port: int | None = None
    dst_port: int | None = None
    protocol: str | None = None
    action: str | None = None

    logon_id: str | None = None
    session_type: str | None = None

    asset_hint: str | None = None
    identity_hint: str | None = None


class AuthObservationIn(ObservationEnvelope):
    source_type: Literal["auth"] = "auth"

    username: str
    domain: str | None = None
    ip_address: str | None = None
    hostname: str | None = None
    
    auth_event_type: str # logon_success, logon_failure, account_locked, etc.
    auth_method: str | None = None # ntlm, kerberos, vpn, web
    
    result_code: str | None = None 
    reason: str | None = None
    
    asset_hint: str | None = None
    identity_hint: str | None = None


class ObservationPersisted(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    asset_id: int | None = None
    source_type: str
    source_system: str
    source_record_uid: str | None = None
    environment: str
    tenant: str | None = None
    site: str | None = None
    segment: str | None = None
    classification_basis: str | None = None
    context_rule_id: int | None = None
    observed_at: datetime
    collector_id: str | None = None
    sensor_id: str | None = None
    asset_hint: str | None = None
    identity_hint: str | None = None
    match_status: MatchStatus
    match_confidence: int
    match_reason: str | None = None
    created_at: datetime


class ObservationBatchResult(BaseModel):
    source_type: SourceType
    processed: int
    created: int
    duplicates: int
    matched: int
    ambiguous: int
    unresolved: int
    created_assets: int
    errors: int
    ingested_at: datetime
