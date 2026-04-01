# Discovery Runtime Stabilization - 2026-03-17

## Objective
- Make the `xdr-platform` command center reflect live operational discovery instead of looking frozen on canonical inventory numbers.
- Stabilize local `flow/dhcp/dns` ingestion so operational KPIs keep moving without deadlocks or stale pipeline state.

## Root Causes Confirmed
1. `telemetry-replay` was not guaranteed in the default local runtime path, so the collector could stay alive with zero live datagrams.
2. `run_observation_ingest` and `run_telemetry_ingest` were overlapping in `arq`, creating write contention and `deadlock detected` on `xdr_observed_asset`.
3. Pipeline freshness state in `xdr_telemetry_pipeline_state.metadata_json.last_new_doc_at` could remain stale even when `last_cursor_at` had already advanced.
4. The `Command Center` operational banner was reading audit-style source status, so it could show hidden historical offline sources even when the operational path was healthy.

## Implementation

### Runtime / Compose
- `telemetry-collector` and `telemetry-replay` now participate in the default local compose path.
- Local replay and ingest throughput were rebalanced to keep the pipeline advancing without flooding the backend.

### Worker Concurrency Control
- Added single-flight advisory locks in `arq` jobs to prevent overlapping executions of:
  - `run_glpi_sync`
  - `run_ldap_sync`
  - `run_telemetry_ingest`
  - `run_observation_ingest`
  - `run_observation_context_backfill`
- Reduced `WorkerSettings.max_jobs` from `5` to `3` to lower unnecessary write pressure.

### Observation Ingest Hardening
- Forced `flush()` before observed-asset link lookup.
- Wrapped link lookup with `no_autoflush` to avoid query-triggered flushes competing on the same observed asset rows.

### Pipeline State Consistency
- `last_new_doc_at` is now written using a fresh dictionary copy so SQLAlchemy persists the JSONB change.
- When no new hits arrive, the service still keeps `last_new_doc_at` aligned with the latest known cursor.
- The operational reader now uses the max of `metadata_json.last_new_doc_at` and `last_cursor_at`, so stale JSON metadata cannot override a newer cursor.

### Dashboard Consistency
- `get_operational_health_summary()` now supports explicit `view`.
- `dashboard` now requests `view="operational"` for the banner health summary.

## Files Changed
- `/home/workbench/code/apps/xdr-platform/docker-compose.yml`
- `/home/workbench/code/apps/xdr-platform/telemetry/replay/main.py`
- `/home/workbench/code/apps/xdr-platform/telemetry/ops/validate_phase1_sources.py`
- `/home/workbench/code/apps/xdr-platform/.env.example`
- `/home/workbench/code/apps/xdr-platform/backend/app/workers/arq_worker.py`
- `/home/workbench/code/apps/xdr-platform/backend/app/services/observation_ingest_service.py`
- `/home/workbench/code/apps/xdr-platform/backend/app/services/observation_collection_service.py`
- `/home/workbench/code/apps/xdr-platform/backend/app/services/telemetry_service.py`
- `/home/workbench/code/apps/xdr-platform/backend/app/api/v1/dashboard.py`

## Final Runtime Validation

### API
- `GET http://127.0.0.1:8099/api/v1/dashboard`
  - `operational_health.healthy_sources = 3`
  - `operational_health.stale_sources = 0`
  - `operational_health.offline_sources = 0`
  - `online_assets_30m = 310`
  - `assets_with_signal_24h = 310`
  - `asset_observations_total = 57855`
  - `asset_observations_24h = 55644`
  - `last_observation_at = 2026-03-17T21:08:48Z`

### Source Gate
- `python telemetry/ops/validate_phase1_sources.py --environment prod --view operational --max-minutes-since-doc 10`
  - `wave0_gate.pass = true`
  - `flow`, `dhcp`, `dns` all `healthy`
  - all three sources had `minutes_since_last_new_doc` below the threshold

### Browser
- Live UI validated at `http://localhost:5173/`
- `Command Center` now shows:
  - `Inventario Canonico` separated from `Descoberta Operacional`
  - dynamic operational counts increasing over time
  - `Coletores com sinal 24h = 3`
  - no misleading operational degradation banner once `offline_sources = 0`

## Current Product Truth
- Canonical inventory remains largely GLPI-derived.
- Operational discovery is now live in local runtime through replayed `flow/dhcp/dns`.
- The command center is no longer falsely static: operational cards move as ingestion advances.

## Remaining Limits
- `zeek`, `suricata`, and `endpoint` remain without live local inputs in this phase.
- Discovery is currently driven by replay/simulation for local validation; production-grade source activation still depends on the real collectors/sensors path.
