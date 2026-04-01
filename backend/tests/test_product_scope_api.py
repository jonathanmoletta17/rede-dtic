from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.v1 import assets as assets_api
from app.api.v1.assets import get_asset, get_asset_full_profile, list_assets
from app.api.v1.dashboard import get_dashboard
from app.api.v1.metrics import get_auth_signals, get_data_quality, get_service_desk
from app.api.v1.telemetry import telemetry_coverage, telemetry_status
from app.config import settings
from app.services.asset_service import AssetService
from app.services.asset_online_status_service import AssetOnlineStatusService
from app.services.fingerprint_service import FingerprintService
from app.services.identity_canonical_service import IdentityCanonicalService
from app.services.product_scope_service import ProductQualityService, ProductScopeService
from app.services.telemetry_service import OpenSearchTelemetryClient, TelemetryObservabilityService


class FakeScalarResult:
    def __init__(self, values):
        self._values = values

    def all(self):
        return self._values


class FakeResult:
    def __init__(self, *, scalar=None, rows=None, scalar_rows=None):
        self._scalar = scalar
        self._rows = rows or []
        self._scalar_rows = scalar_rows if scalar_rows is not None else self._rows

    def scalar(self):
        return self._scalar

    def all(self):
        return self._rows

    def one(self):
        if not self._rows:
            raise AssertionError("Expected one row")
        return self._rows[0]

    def scalars(self):
        return FakeScalarResult(self._scalar_rows)


class SequenceSession:
    def __init__(self, results):
        self._results = list(results)

    async def execute(self, _query):
        if not self._results:
            raise AssertionError("Unexpected db.execute call")
        return self._results.pop(0)


@pytest.mark.asyncio
async def test_dashboard_uses_global_inventory_and_prod_operational_scope(monkeypatch):
    telemetry_calls: dict[str, str] = {}

    async def fake_count_online_assets(_db, *, environment="prod"):
        telemetry_calls["online_assets"] = environment
        return 7

    async def fake_coverage_report(_db, *, hours, environment="prod"):
        telemetry_calls["coverage"] = environment
        assert hours == 24
        return {"assets_with_signal_24h": 9}

    async def fake_operational_health(_db, *, environment="prod", view="operational"):
        telemetry_calls["health"] = environment
        assert view == "operational"
        return {
            "healthy_sources": 1,
            "stale_sources": 2,
            "offline_sources": 3,
            "last_ingest_at": datetime(2026, 3, 16, 9, 0, tzinfo=timezone.utc),
        }

    async def fake_canonical_counts(_db):
        return (18, 14)

    async def fake_correlated_count(_db):
        return 11

    async def fake_quality_summary(_db):
        return {
            "synthetic_assets_excluded": 3,
            "assets_without_ip": 2,
            "identity_ad_coverage_pct": 12.5,
            "linked_tickets_pct": 4.8,
            "ad_sync_status": "healthy",
            "ad_sync_mode": "manual-run",
            "ad_last_sync_at": datetime(2026, 3, 16, 8, 45, tzinfo=timezone.utc),
            "ad_sync_age_minutes": 15,
        }

    async def fake_inventory_summary(_db):
        return {
            "total_assets": 42,
            "total_monitors": 6,
            "monitored_assets": 5,
            "glpi_assets": 40,
            "non_glpi_assets": 2,
            "glpi_monitors": 6,
        }

    async def fake_discovery_summary(_db, *, hours, environment="prod"):
        telemetry_calls["discovery"] = environment
        assert hours == 24
        return {
            "observed_assets_total": 17,
            "observed_assets_24h": 4,
            "asset_observations_total": 120,
            "asset_observations_24h": 8,
            "known_collectors": 3,
            "collectors_with_signal_24h": 1,
            "collectors_without_signal_24h": 2,
            "legacy_collectors_hidden": 4,
            "last_observation_at": datetime(2026, 3, 16, 8, 55, tzinfo=timezone.utc),
        }

    monkeypatch.setattr(AssetOnlineStatusService, "count_online_assets", fake_count_online_assets)
    monkeypatch.setattr(TelemetryObservabilityService, "get_coverage_report", fake_coverage_report)
    monkeypatch.setattr(
        TelemetryObservabilityService,
        "get_operational_health_summary",
        fake_operational_health,
    )
    monkeypatch.setattr(
        TelemetryObservabilityService,
        "get_discovery_summary",
        fake_discovery_summary,
    )
    monkeypatch.setattr(IdentityCanonicalService, "get_canonical_counts", fake_canonical_counts)
    monkeypatch.setattr(
        IdentityCanonicalService,
        "get_correlated_active_canonical_count",
        fake_correlated_count,
    )
    monkeypatch.setattr(ProductScopeService, "get_inventory_composition_summary", fake_inventory_summary)
    monkeypatch.setattr(ProductQualityService, "get_data_quality_summary", fake_quality_summary)

    db = SequenceSession(
        [
          FakeResult(scalar=4),
          FakeResult(scalar=9),
          FakeResult(rows=[("Dell", 10)]),
          FakeResult(rows=[("10.0.0.0/24", 12)]),
          FakeResult(rows=[(1, 4)]),
          FakeResult(scalar=2),
          FakeResult(
              scalar_rows=[
                  SimpleNamespace(
                      id=99,
                      target="10.0.0.0/24",
                      target_type="subnet",
                      profile="standard",
                      status="completed",
                      threads=10,
                      total_hosts=5,
                      scanned_hosts=5,
                      alive_hosts=4,
                      hosts_success=4,
                      hosts_denied=0,
                      monitors_found=1,
                      progress=100.0,
                      arq_job_id=None,
                      error_message=None,
                      created_at=datetime(2026, 3, 16, 8, 0, tzinfo=timezone.utc),
                      started_at=None,
                      finished_at=None,
                  )
              ]
          ),
        ]
    )

    response = await get_dashboard(environment="lab", db=db)

    assert response.inventory_scope == "global"
    assert response.operational_scope == "prod"
    assert response.environment_scope == "prod"
    assert response.online_assets_30m == 7
    assert response.assets_with_signal_24h == 9
    assert response.glpi_assets == 40
    assert response.non_glpi_assets == 2
    assert response.total_monitors == 6
    assert response.monitored_assets == 5
    assert response.glpi_monitors == 6
    assert response.observed_assets_total == 17
    assert response.observed_assets_24h == 4
    assert response.asset_observations_total == 120
    assert response.asset_observations_24h == 8
    assert response.known_collectors == 3
    assert response.collectors_with_signal_24h == 1
    assert response.collectors_without_signal_24h == 2
    assert response.legacy_collectors_hidden == 4
    assert response.scan_jobs_24h == 1
    assert response.scan_alive_hosts_24h == 4
    assert response.scan_new_assets_24h == 2
    assert response.operational_health.offline_sources == 3
    assert response.excluded_synthetic_assets == 3
    assert response.assets_without_ip == 2
    assert response.identity_ad_coverage_pct == 12.5
    assert response.linked_tickets_pct == 4.8
    assert response.ad_sync_status == "healthy"
    assert response.ad_sync_mode == "manual-run"
    assert response.ad_sync_age_minutes == 15
    assert telemetry_calls == {
        "online_assets": "prod",
        "coverage": "prod",
        "health": "prod",
        "discovery": "prod",
    }


@pytest.mark.asyncio
async def test_data_quality_exposes_ad_sync_and_identity_risk_signals(monkeypatch):
    monkeypatch.setattr(settings, "AD_LDAP_ENABLED", False)
    db = SequenceSession(
        [
            FakeResult(scalar=830),
            FakeResult(scalar=8),
            FakeResult(scalar=41),
            FakeResult(
                rows=[
                    (
                        "user-a",
                        "user-a",
                        "User A",
                        "CN=User A,OU=DPO,OU=CC,OU=USUARIOS,DC=PPIRATINI,DC=INTRA,DC=RS,DC=GOV,DC=BR",
                        1770000000,
                        5,
                        True,
                        False,
                        0,
                    ),
                    (
                        "user-a",
                        "user-a",
                        "User A",
                        None,
                        None,
                        0,
                        True,
                        False,
                        0,
                    ),
                    (
                        "svc-glpi",
                        "svc-glpi",
                        "Servico GLPI",
                        "CN=Servico GLPI,OU=T2-Service Accounts,OU=CC,OU=USUARIOS,DC=PPIRATINI,DC=INTRA,DC=RS,DC=GOV,DC=BR",
                        1771000000,
                        2,
                        True,
                        True,
                        0,
                    ),
                    (
                        "locked-user",
                        "locked-user",
                        "Locked User",
                        "CN=Locked User,OU=SUPORTE,OU=CC,OU=USUARIOS,DC=PPIRATINI,DC=INTRA,DC=RS,DC=GOV,DC=BR",
                        1772000000,
                        0,
                        False,
                        False,
                        1773000000,
                    ),
                ]
            ),
            FakeResult(scalar=datetime.now(timezone.utc) - timedelta(minutes=30)),
            FakeResult(scalar=4052),
            FakeResult(scalar=0),
            FakeResult(scalar=0),
        ]
    )

    payload = await ProductQualityService.get_data_quality_summary(db)

    assert payload["total_assets"] == 830
    assert payload["synthetic_assets_excluded"] == 8
    assert payload["assets_without_ip"] == 41
    assert payload["total_identities"] == 3
    assert payload["identities_with_dn"] == 3
    assert payload["identities_with_last_logon"] == 3
    assert payload["identities_with_bad_pwd"] == 2
    assert payload["identities_disabled"] == 1
    assert payload["identities_service_accounts"] == 1
    assert payload["identities_locked"] == 1
    assert payload["ad_sync_status"] == "healthy"
    assert payload["ad_sync_mode"] == "manual-run"
    assert payload["ad_sync_age_minutes"] == 30
    assert payload["top_bad_password_users"][0]["username"] == "user-a"
    assert payload["top_bad_password_users"][0]["bad_pwd_count"] == 5
    assert payload["top_organizational_units"][0]["ou"] == "CC / DPO"


@pytest.mark.asyncio
async def test_telemetry_status_and_coverage_remain_environment_aware(monkeypatch):
    async def fake_ping(self):
        return True

    async def fake_dataprepper():
        return True

    async def fake_snapshots(_db, *, environment="prod", view="operational"):
        assert view == "operational"
        if environment == "lab":
            return {
                "items": [
                    {"quality_status": "healthy", "status": "healthy"},
                    {"quality_status": "stale", "status": "stale"},
                ],
                "clock_skew_sources": 1,
                "legacy_hidden_count": 2,
            }
        return {
            "items": [
                {"quality_status": "offline", "status": "offline"},
            ],
            "clock_skew_sources": 0,
            "legacy_hidden_count": 0,
        }

    async def fake_open_skew_alerts(_db, *, environment="prod"):
        return 3 if environment == "lab" else 1

    async def fake_coverage(_db, *, hours, environment="prod"):
        assert hours == 24
        if environment == "lab":
            return {
                "total_assets": 100,
                "assets_with_signal_24h": 80,
                "coverage_pct": 80.0,
                "by_segment": [],
                "gaps": [],
                "generated_at": datetime(2026, 3, 16, 9, 0, tzinfo=timezone.utc),
            }
        return {
            "total_assets": 100,
            "assets_with_signal_24h": 5,
            "coverage_pct": 5.0,
            "by_segment": [],
            "gaps": [],
            "generated_at": datetime(2026, 3, 16, 9, 0, tzinfo=timezone.utc),
        }

    monkeypatch.setattr(OpenSearchTelemetryClient, "ping", fake_ping)
    monkeypatch.setattr(TelemetryObservabilityService, "check_dataprepper", fake_dataprepper)
    monkeypatch.setattr(TelemetryObservabilityService, "get_source_snapshots", fake_snapshots)
    monkeypatch.setattr(
        TelemetryObservabilityService,
        "get_open_clock_skew_alert_count",
        fake_open_skew_alerts,
    )
    monkeypatch.setattr(TelemetryObservabilityService, "get_coverage_report", fake_coverage)

    db = SequenceSession([])

    lab_status = await telemetry_status(environment="lab", view="operational", db=db)
    prod_status = await telemetry_status(environment="prod", view="operational", db=db)
    lab_coverage = await telemetry_coverage(environment="lab", db=db)
    prod_coverage = await telemetry_coverage(environment="prod", db=db)

    assert lab_status.environment_scope == "lab"
    assert prod_status.environment_scope == "prod"
    assert lab_status.healthy_sources == 1
    assert prod_status.offline_sources == 1
    assert lab_status.skew_alert_open_count == 3
    assert prod_status.skew_alert_open_count == 1
    assert lab_coverage.environment_scope == "lab"
    assert prod_coverage.environment_scope == "prod"
    assert lab_coverage.coverage_pct == 80.0
    assert prod_coverage.coverage_pct == 5.0


@pytest.mark.asyncio
async def test_list_assets_uses_prod_telemetry_scope_even_when_lab_requested(monkeypatch):
    telemetry_calls: list[str] = []
    recent_ts = datetime.now(timezone.utc) - timedelta(minutes=5)

    async def fake_last_telemetry(_db, asset_ids, *, environment="prod"):
        telemetry_calls.append(environment)
        return {int(asset_id): recent_ts for asset_id in asset_ids}

    monkeypatch.setattr(
        AssetOnlineStatusService,
        "get_last_telemetry_by_asset_id",
        fake_last_telemetry,
    )
    async def fake_fingerprint_map(*_args, **_kwargs):
        return {}

    monkeypatch.setattr(assets_api, "_load_fingerprint_map", fake_fingerprint_map)

    db = SequenceSession(
        [
            FakeResult(scalar=1),
            FakeResult(
                scalar_rows=[
                    SimpleNamespace(
                        id=1,
                        ip="10.0.0.10",
                        hostname="srv-01",
                        name="srv-01",
                        os_name="Linux",
                        device_type="server",
                        is_online=True,
                        subnet="10.0.0.0/24",
                        manufacturer="Dell",
                        last_seen=recent_ts,
                    )
                ]
            ),
        ]
    )

    response = await list_assets(
        search=None,
        device_type=None,
        is_online=None,
        online_status=None,
        environment="lab",
        subnet=None,
        limit=200,
        offset=0,
        db=db,
    )

    assert telemetry_calls == ["prod"]
    assert response["items"][0]["online_status"] == "online"
    assert response["items"][0]["last_telemetry_at"] == recent_ts


@pytest.mark.asyncio
async def test_get_asset_uses_prod_telemetry_scope_even_when_lab_requested(monkeypatch):
    telemetry_calls: list[str] = []
    recent_ts = datetime.now(timezone.utc) - timedelta(minutes=10)

    async def fake_get_by_id(_db, asset_id):
        assert asset_id == 7
        return SimpleNamespace(
            id=7,
            ip="10.0.0.7",
            hostname="db-01",
            name="db-01",
            os_name="Linux",
            device_type="server",
            is_online=True,
            serial="SER-7",
            manufacturer="Dell",
            model="R740",
            mac_address="00:11:22:33:44:55",
            last_seen=recent_ts,
        )

    async def fake_last_telemetry(_db, asset_ids, *, environment="prod"):
        telemetry_calls.append(environment)
        return {7: recent_ts}

    monkeypatch.setattr(AssetService, "get_by_id", fake_get_by_id)
    monkeypatch.setattr(
        AssetOnlineStatusService,
        "get_last_telemetry_by_asset_id",
        fake_last_telemetry,
    )
    async def fake_asset_fingerprint(*_args, **_kwargs):
        return {}

    monkeypatch.setattr(FingerprintService, "get_asset_fingerprint", fake_asset_fingerprint)

    response = await get_asset(asset_id=7, environment="lab", db=SequenceSession([]))

    assert telemetry_calls == ["prod"]
    assert response["online_status"] == "online"
    assert response["last_telemetry_at"] == recent_ts


@pytest.mark.asyncio
async def test_get_asset_hides_synthetic_records(monkeypatch):
    async def fake_get_by_id(_db, asset_id):
        assert asset_id == 99
        return SimpleNamespace(
            id=99,
            name="test-probe-live",
            hostname="test-probe-live",
            source="manual-flow-check",
        )

    monkeypatch.setattr(AssetService, "get_by_id", fake_get_by_id)

    with pytest.raises(HTTPException) as exc:
        await get_asset(asset_id=99, environment="prod", db=SequenceSession([]))

    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_get_asset_full_profile_uses_prod_scope(monkeypatch):
    captured: dict[str, str] = {}
    asset = SimpleNamespace(id=5, name="srv-05")

    async def fake_get_by_id(_db, asset_id):
        assert asset_id == 5
        return asset

    async def fake_get_full_profile(_db, found_asset, *, environment="prod"):
        assert found_asset is asset
        captured["environment"] = environment
        return {"asset": {"id": 5}}

    monkeypatch.setattr(AssetService, "get_by_id", fake_get_by_id)
    monkeypatch.setattr(AssetService, "get_full_profile", fake_get_full_profile)

    response = await get_asset_full_profile(asset_id=5, db=SequenceSession([]))

    assert captured["environment"] == "prod"
    assert response == {"asset": {"id": 5}}


@pytest.mark.asyncio
async def test_metrics_data_quality_endpoint_returns_quality_summary(monkeypatch):
    async def fake_quality_summary(_db):
        return {
            "total_assets": 100,
            "synthetic_assets_excluded": 3,
            "assets_without_ip": 2,
            "total_identities": 50,
            "identities_with_dn": 8,
            "identities_with_last_logon": 4,
            "identities_with_bad_pwd": 1,
            "identity_ad_coverage_pct": 16.0,
            "identity_last_logon_coverage_pct": 8.0,
            "total_tickets": 10,
            "linked_asset_tickets": 1,
            "linked_requester_tickets": 0,
            "linked_tickets_pct": 10.0,
        }

    monkeypatch.setattr(ProductQualityService, "get_data_quality_summary", fake_quality_summary)

    response = await get_data_quality(db=SequenceSession([]))

    assert response["synthetic_assets_excluded"] == 3
    assert response["identity_ad_coverage_pct"] == 16.0


@pytest.mark.asyncio
async def test_metrics_auth_signals_endpoint_returns_auth_summary(monkeypatch):
    captured: dict[str, int] = {}

    async def fake_auth_summary(_db, *, hours, limit_users, limit_events):
        captured["hours"] = hours
        captured["limit_users"] = limit_users
        captured["limit_events"] = limit_events
        return {
            "window_hours": hours,
            "summary": {
                "failed_logon_24h": 3,
                "lockout_events_24h": 1,
                "logon_success_24h": 6,
                "distinct_failed_users_24h": 2,
                "identities_with_bad_pwd_now": 4,
                "locked_identities_now": 1,
            },
            "top_failed_users_24h": [],
            "locked_identities": [],
            "recent_auth_events": [],
        }

    monkeypatch.setattr(ProductQualityService, "get_auth_signals_summary", fake_auth_summary)

    response = await get_auth_signals(hours=12, limit_users=7, limit_events=33, db=SequenceSession([]))

    assert response["summary"]["failed_logon_24h"] == 3
    assert captured == {"hours": 12, "limit_users": 7, "limit_events": 33}


@pytest.mark.asyncio
async def test_metrics_service_desk_endpoint_returns_service_summary(monkeypatch):
    async def fake_service_summary(_db):
        return {
            "total_tickets": 10,
            "open_tickets": 7,
            "linked_asset_tickets": 1,
            "linked_requester_tickets": 0,
            "linked_asset_pct": 10.0,
            "linked_requester_pct": 0.0,
            "buckets": [{"bucket": "auth", "total": 4, "open": 3}],
            "recent_tickets": [{"id": 1, "title": "Senha expirada", "status": 2}],
        }

    monkeypatch.setattr(ProductQualityService, "get_service_desk_summary", fake_service_summary)

    response = await get_service_desk(db=SequenceSession([]))

    assert response["open_tickets"] == 7
    assert response["buckets"][0]["bucket"] == "auth"
