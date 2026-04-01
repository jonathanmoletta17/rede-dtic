param(
    [string]$ApiBase = "http://localhost:8099/api/v1",
    [string]$Environment = "prod",
    [ValidateSet("operational", "audit")]
    [string]$View = "operational",
    [string]$OutputRoot = "laboratorio/evidencias"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Write-Step {
    param([string]$Message)
    Write-Host "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] $Message"
}

function Save-ApiJson {
    param(
        [string]$Name,
        [string]$Url,
        [string]$OutFile
    )
    Write-Step "GET $Name"
    $response = Invoke-RestMethod -Uri $Url -Method Get -TimeoutSec 90
    if ($response -is [string]) {
        # FastAPI may return JSON as raw string when content-type negotiation changes.
        # Keep raw payload to avoid lossy key normalization in PowerShell.
        $response | Out-File -FilePath $OutFile -Encoding UTF8
        return
    }
    $response | ConvertTo-Json -Depth 30 | Out-File -FilePath $OutFile -Encoding UTF8
}

function Save-DbQueryCsv {
    param(
        [string]$Name,
        [string]$Sql,
        [string]$OutFile
    )
    Write-Step "SQL $Name"
    $cmd = @(
        "compose", "exec", "-T", "db",
        "psql", "-U", "xdr", "-d", "xdr_db",
        "-X", "--csv", "-P", "pager=off", "-P", "footer=off", "-c", $Sql
    )
    $output = docker @cmd
    $output | Out-File -FilePath $OutFile -Encoding UTF8
}

$timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$outDir = Join-Path $OutputRoot $timestamp
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

Write-Step "Snapshot dir: $outDir"

# Infra snapshot
Write-Step "docker compose ps"
docker compose ps --format "table {{.Name}}`t{{.Status}}`t{{.Ports}}" | Out-File -FilePath (Join-Path $outDir "docker_compose_ps.txt") -Encoding UTF8

# API snapshot
Save-ApiJson -Name "dashboard" -Url "$ApiBase/dashboard?environment=$Environment" -OutFile (Join-Path $outDir "api_dashboard.json")
Save-ApiJson -Name "telemetry_status" -Url "$ApiBase/telemetry/status?environment=$Environment&view=$View" -OutFile (Join-Path $outDir "api_telemetry_status.json")
Save-ApiJson -Name "telemetry_sources" -Url "$ApiBase/telemetry/sources?environment=$Environment&view=$View" -OutFile (Join-Path $outDir "api_telemetry_sources.json")
Save-ApiJson -Name "telemetry_coverage" -Url "$ApiBase/telemetry/coverage?environment=$Environment" -OutFile (Join-Path $outDir "api_telemetry_coverage.json")
Save-ApiJson -Name "telemetry_pipeline_metrics" -Url "$ApiBase/telemetry/pipeline-metrics?environment=$Environment" -OutFile (Join-Path $outDir "api_telemetry_pipeline_metrics.json")

# DB snapshot (read-only SELECT)
Save-DbQueryCsv -Name "asset_totals" -Sql @"
SELECT
  COUNT(*) AS total_assets,
  COUNT(*) FILTER (WHERE source LIKE 'glpi_%') AS glpi_assets,
  COUNT(*) FILTER (WHERE source LIKE 'observation_%' OR COALESCE(discovery_method,'') LIKE 'observation_%') AS observation_assets,
  COUNT(*) FILTER (WHERE ip IS NULL OR btrim(ip) = '' OR ip LIKE 'fe80:%') AS assets_without_ipv4
FROM xdr_asset;
"@ -OutFile (Join-Path $outDir "db_asset_totals.csv")

Save-DbQueryCsv -Name "asset_source_breakdown" -Sql @"
SELECT source, COUNT(*) AS total
FROM xdr_asset
GROUP BY source
ORDER BY total DESC, source;
"@ -OutFile (Join-Path $outDir "db_asset_source_breakdown.csv")

Save-DbQueryCsv -Name "asset_discovery_method_breakdown" -Sql @"
SELECT COALESCE(discovery_method, '(null)') AS discovery_method, COUNT(*) AS total
FROM xdr_asset
GROUP BY COALESCE(discovery_method, '(null)')
ORDER BY total DESC, discovery_method;
"@ -OutFile (Join-Path $outDir "db_asset_discovery_method_breakdown.csv")

Save-DbQueryCsv -Name "asset_ip_quality" -Sql @"
SELECT
  COUNT(*) FILTER (WHERE ip ~ '^[0-9]+([.][0-9]+){3}$') AS ipv4_valid,
  COUNT(*) FILTER (WHERE ip ~ '^[0-9]+([.][0-9]+){3}/[0-9]+$') AS ipv4_with_cidr,
  COUNT(*) FILTER (WHERE ip LIKE 'fe80:%') AS ipv6_link_local,
  COUNT(*) FILTER (WHERE ip IS NULL OR btrim(ip) = '') AS ip_empty
FROM xdr_asset;
"@ -OutFile (Join-Path $outDir "db_asset_ip_quality.csv")

Save-DbQueryCsv -Name "observation_counts_by_source" -Sql @"
SELECT
  source_type,
  COUNT(*) AS total_observations,
  COUNT(DISTINCT COALESCE(NULLIF(lower(hostname), ''), NULLIF(src_ip, ''), NULLIF(dst_ip, ''), NULLIF(mac_address, ''), NULLIF(lower(asset_hint), ''))) AS distinct_entities,
  COUNT(*) FILTER (WHERE asset_id IS NULL) AS unlinked_observations,
  MAX(observed_at) AS last_observed_at
FROM xdr_asset_observation
GROUP BY source_type
ORDER BY source_type;
"@ -OutFile (Join-Path $outDir "db_observation_counts_by_source.csv")

Save-DbQueryCsv -Name "observation_counts_by_source_and_environment" -Sql @"
SELECT
  source_type,
  COALESCE(environment, 'prod') AS environment,
  COUNT(*) AS total_observations,
  COUNT(DISTINCT asset_id) AS distinct_assets,
  MAX(observed_at) AS last_observed_at
FROM xdr_asset_observation
GROUP BY source_type, COALESCE(environment, 'prod')
ORDER BY source_type, environment;
"@ -OutFile (Join-Path $outDir "db_observation_counts_by_source_and_environment.csv")

Save-DbQueryCsv -Name "observation_signal_windows" -Sql @"
SELECT
  COUNT(DISTINCT asset_id) FILTER (WHERE observed_at >= now() - interval '24 hours') AS assets_signal_24h_all_env,
  COUNT(DISTINCT asset_id) FILTER (WHERE observed_at >= now() - interval '24 hours' AND COALESCE(environment, 'prod')='prod') AS assets_signal_24h_prod,
  COUNT(DISTINCT asset_id) FILTER (WHERE observed_at >= now() - interval '24 hours' AND COALESCE(environment, 'prod')='lab') AS assets_signal_24h_lab,
  COUNT(DISTINCT asset_id) FILTER (WHERE observed_at >= now() - interval '30 minutes' AND COALESCE(environment, 'prod')='prod') AS assets_signal_30m_prod
FROM xdr_asset_observation
WHERE asset_id IS NOT NULL;
"@ -OutFile (Join-Path $outDir "db_observation_signal_windows.csv")

Save-DbQueryCsv -Name "event_counts_by_source_and_environment" -Sql @"
SELECT
  source,
  COALESCE(raw_data->>'environment', 'prod') AS environment,
  COUNT(*) AS total_events,
  COUNT(*) FILTER (WHERE timestamp >= now() - interval '24 hours') AS total_events_24h,
  COUNT(DISTINCT asset_id) FILTER (WHERE timestamp >= now() - interval '24 hours') AS distinct_assets_24h,
  MAX(timestamp) AS last_event_at
FROM xdr_event
GROUP BY source, COALESCE(raw_data->>'environment', 'prod')
ORDER BY source, environment;
"@ -OutFile (Join-Path $outDir "db_event_counts_by_source_and_environment.csv")

Save-DbQueryCsv -Name "top_assets_by_signal" -Sql @"
SELECT
  a.id,
  a.name,
  a.ip,
  a.source,
  a.discovery_method,
  MAX(o.observed_at) AS last_signal_at,
  COUNT(*) AS signal_count
FROM xdr_asset a
JOIN xdr_asset_observation o ON o.asset_id = a.id
GROUP BY a.id, a.name, a.ip, a.source, a.discovery_method
ORDER BY signal_count DESC, a.id
LIMIT 50;
"@ -OutFile (Join-Path $outDir "db_top_assets_by_signal.csv")

Save-DbQueryCsv -Name "assets_with_signal_24h_prod" -Sql @"
SELECT
  a.id,
  a.name,
  a.ip,
  a.source,
  MAX(o.observed_at) AS last_signal_at,
  COUNT(*) AS signal_count_24h
FROM xdr_asset a
JOIN xdr_asset_observation o ON o.asset_id = a.id
WHERE o.observed_at >= now() - interval '24 hours'
  AND COALESCE(o.environment, 'prod') = 'prod'
GROUP BY a.id, a.name, a.ip, a.source
ORDER BY last_signal_at DESC, signal_count_24h DESC
LIMIT 200;
"@ -OutFile (Join-Path $outDir "db_assets_with_signal_24h_prod.csv")

Save-DbQueryCsv -Name "observed_asset_overview" -Sql @"
SELECT
  COUNT(*) AS observed_assets_total,
  COUNT(*) FILTER (WHERE l.asset_id IS NULL) AS observed_without_inventory_link
FROM xdr_observed_asset oa
LEFT JOIN xdr_observed_asset_link l ON l.observed_asset_id = oa.id;
"@ -OutFile (Join-Path $outDir "db_observed_asset_overview.csv")

Save-DbQueryCsv -Name "monitor_overview" -Sql @"
SELECT
  COUNT(*) AS total_monitors,
  COUNT(DISTINCT asset_id) AS assets_with_monitors,
  COUNT(*) FILTER (WHERE asset_id IS NULL) AS monitors_without_asset,
  COUNT(*) FILTER (WHERE manufacturer IS NULL OR btrim(manufacturer) = '') AS monitors_without_manufacturer,
  MIN(first_seen) AS first_seen_min,
  MAX(last_seen) AS last_seen_max
FROM xdr_monitor;
"@ -OutFile (Join-Path $outDir "db_monitor_overview.csv")

Save-DbQueryCsv -Name "monitor_manufacturer_breakdown" -Sql @"
SELECT
  COALESCE(manufacturer, '(null)') AS manufacturer,
  COUNT(*) AS total
FROM xdr_monitor
GROUP BY COALESCE(manufacturer, '(null)')
ORDER BY total DESC, manufacturer
LIMIT 50;
"@ -OutFile (Join-Path $outDir "db_monitor_manufacturer_breakdown.csv")

Save-DbQueryCsv -Name "context_map_rules" -Sql @"
SELECT
  id,
  environment,
  tenant,
  match_type,
  match_value,
  site,
  segment,
  priority,
  is_active
FROM xdr_observation_context_map
ORDER BY priority ASC, match_type ASC, match_value ASC;
"@ -OutFile (Join-Path $outDir "db_context_map_rules.csv")

@"
snapshot_timestamp=$timestamp
api_base=$ApiBase
environment=$Environment
view=$View
output_dir=$outDir
mode=read-only
"@ | Out-File -FilePath (Join-Path $outDir "snapshot_metadata.txt") -Encoding UTF8

Write-Step "Snapshot concluido com sucesso."
Write-Host "Evidencias em: $outDir"
