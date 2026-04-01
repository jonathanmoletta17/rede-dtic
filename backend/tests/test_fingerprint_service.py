from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.services.collection_credentials_service import CollectionCredentialsService
from app.services.fingerprint_service import FingerprintService, is_synthetic_mac, normalize_mac
from app.services.snmp_enrichment_service import SNMPEnrichmentService
from app.services.wmi_enrichment_service import WMIEnrichmentService


def test_collection_credential_scope_matches_by_cidr_and_tenant():
    cidr_credential = SimpleNamespace(scope_type="cidr", scope_value="10.0.0.0/24")
    tenant_credential = SimpleNamespace(scope_type="tenant", scope_value="dtic")

    assert CollectionCredentialsService._matches_scope(
        cidr_credential,
        asset_id=1,
        hostname="srv-01",
        ip_address="10.0.0.55",
        tenant="dtic",
    )
    assert not CollectionCredentialsService._matches_scope(
        cidr_credential,
        asset_id=1,
        hostname="srv-01",
        ip_address="10.0.1.55",
        tenant="dtic",
    )
    assert CollectionCredentialsService._matches_scope(
        tenant_credential,
        asset_id=1,
        hostname="srv-01",
        ip_address="10.0.0.55",
        tenant="DTIC",
    )


def test_synthetic_mac_detection_and_normalization():
    assert normalize_mac("02:00:00:00:51:be") == "0200000051be"
    assert is_synthetic_mac("02:00:00:00:51:be")
    assert not is_synthetic_mac("AA:BB:CC:DD:EE:FF")


def test_classify_asset_prefers_snmp_switch_signal():
    asset = SimpleNamespace(
        device_type="unknown",
        model=None,
        manufacturer=None,
        os_name=None,
        hostname="sw-core-01",
        name="sw-core-01",
        source="network_scan",
        subnet="10.0.0.0/24",
    )
    network_inventory = SimpleNamespace(
        sysdescr="Cisco Catalyst 9300 Switch",
        sysname="sw-core-01",
        interface_count=48,
    )
    result = FingerprintService.classify_asset(
        asset=asset,
        network_inventory=network_inventory,
        endpoint_inventory=None,
        glpi_inventory=None,
        attachments=[],
        facts=[],
    )
    assert result["category"] == "network"
    assert result["subcategory"] == "switch"
    assert result["asset_profile"] == "managed_switch"
    assert result["status"] == "classified"
    assert result["confidence"] >= 85


def test_classify_asset_falls_back_to_partial_unknown():
    asset = SimpleNamespace(
        device_type="unknown",
        model=None,
        manufacturer=None,
        os_name=None,
        hostname="host-x",
        name="host-x",
        source="network_scan",
        subnet="192.168.0.0/24",
    )
    result = FingerprintService.classify_asset(
        asset=asset,
        network_inventory=None,
        endpoint_inventory=None,
        glpi_inventory=None,
        attachments=[],
        facts=[],
    )
    assert result["category"] == "infrastructure"
    assert result["subcategory"] == "other"
    assert result["status"] == "partial"


def test_snmp_helpers_map_vendor_and_status():
    assert SNMPEnrichmentService._manufacturer_from_descr("Cisco Catalyst 9300") == "Cisco"
    assert SNMPEnrichmentService._manufacturer_from_object_id("1.3.6.1.4.1.9.1.1208") == "Cisco"
    assert SNMPEnrichmentService._status_label("1") == "up"
    assert SNMPEnrichmentService._status_label("2") == "down"


def test_snmp_payload_signal_and_error_normalization():
    assert not SNMPEnrichmentService._payload_has_signal(
        {
            "sysname": None,
            "sysdescr": None,
            "sysobjectid": None,
            "manufacturer": None,
            "model": None,
            "serial": None,
            "firmware": None,
            "interfaces": [],
            "attachments": [],
            "mac_table_entries": 0,
        }
    )
    assert SNMPEnrichmentService._payload_has_signal(
        {
            "sysname": "switch-a",
            "interfaces": [],
            "attachments": [],
            "mac_table_entries": 0,
        }
    )
    assert SNMPEnrichmentService._normalize_error(RuntimeError("request timed out")) == "snmp_collection_timeout"
    assert SNMPEnrichmentService._normalize_error(RuntimeError("unknown user name")) == "snmp_authorization_failed"


def test_wmi_helpers_parse_datetime_and_version():
    assert (
        WMIEnrichmentService._parse_cim_datetime("20260317143030.000000-180")
        == "2026-03-17T14:30:30-03:00"
    )
    assert WMIEnrichmentService._compose_os_version("10.0.17763", "17763") == "10.0.17763 (build 17763)"
