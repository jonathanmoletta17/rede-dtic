# Phase 1 Edge Collectors

This service connects real phase-1 inputs to the telemetry stack without pushing log parsing into the backend.

Current sources:
- `DHCP` via `isc_dhcpd`, `windows_dhcp_csv`, or `jsonl`
- `DNS` via `bind_query` or `jsonl`
- `Flow` via `jsonl` or `NetFlow/IPFIX UDP`
- live `syslog UDP` for `DHCP` and `DNS`

Operational path:

- default baseline:
  `real source log/export -> edge collector -> Vector -> Data Prepper HTTP -> OpenSearch -> ingest workers -> xdr_asset_observation`
- optional streaming fan-out:
  `real source log/export -> edge collector -> Vector -> (Data Prepper HTTP + Redpanda raw/norm fan-out) -> OpenSearch -> ingest workers -> xdr_asset_observation`

## Why this shape

- `DHCP` and `DNS` commonly arrive as log files or forwarded log streams.
- `Flow/IPFIX` can now be accepted directly over UDP for early phase-1 rollout. `jsonl` is still supported when an upstream normalizer already exists.
- The backend stays focused on matching, canonical asset projection, and operational KPIs.

## Runtime

Container command:

```bash
python /app/main.py
```

One-shot validation:

```bash
python /app/main.py --once
```

## Main environment variables

Global:
- `DATAPREPPER_BASE_URL=http://vector-edge`
- `VECTOR_EDGE_CONFIG_PATH=./telemetry/vector/vector-edge.yaml`
- `COLLECTOR_STATE_FILE=/state/collector-state.json`
- `COLLECTOR_LOOP_INTERVAL_SECONDS=30`
- `COLLECTOR_BATCH_SIZE=250`
- `COLLECTOR_MAX_LINES_PER_RUN=1000`
- `COLLECTOR_TIMEZONE=America/Sao_Paulo`
- `COLLECTOR_ENVIRONMENT=prod|lab`
- `COLLECTOR_TENANT=dtic|sis`
- `COLLECTOR_SITE=<site>`
- `COLLECTOR_SEGMENT=<segment>`
- `COLLECTOR_ID=phase1-edge-collector`

DHCP:
- `DHCP_COLLECTOR_ENABLED=true`
- `DHCP_COLLECTOR_MODE=isc_dhcpd|windows_dhcp_csv|jsonl`
- `DHCP_COLLECTOR_PATHS=/inputs/dhcp/*.log`
- `DHCP_COLLECTOR_SOURCE_SYSTEM=dhcp-log`
- `DHCP_COLLECTOR_SENSOR_ID=dhcp-edge-01`
- `DHCP_COLLECTOR_SERVER_IP=10.72.0.1`
- `DHCP_COLLECTOR_RELAY_IP=10.72.0.254`
- `DHCP_COLLECTOR_UDP_ENABLED=true`
- `DHCP_COLLECTOR_UDP_PORT=5514`

DNS:
- `DNS_COLLECTOR_ENABLED=true`
- `DNS_COLLECTOR_MODE=bind_query|jsonl`
- `DNS_COLLECTOR_PATHS=/inputs/dns/*.log`
- `DNS_COLLECTOR_SOURCE_SYSTEM=dns-log`
- `DNS_COLLECTOR_SENSOR_ID=dns-edge-01`
- `DNS_COLLECTOR_UDP_ENABLED=true`
- `DNS_COLLECTOR_UDP_PORT=5515`

Flow:
- `FLOW_COLLECTOR_ENABLED=true`
- `FLOW_COLLECTOR_MODE=jsonl`
- `FLOW_COLLECTOR_PATHS=/inputs/flow/*.jsonl`
- `FLOW_COLLECTOR_SOURCE_SYSTEM=flow-jsonl`
- `FLOW_COLLECTOR_SENSOR_ID=flow-edge-01`
- `FLOW_COLLECTOR_UDP_ENABLED=true`
- `FLOW_COLLECTOR_UDP_PORT=2055`

## Production intent

Recommended real-source patterns:
- DHCP Linux or ISC: tail syslog or a dedicated DHCP log file.
- DHCP Windows: mount DHCP audit CSV files.
- DNS BIND: mount query logs or forward query syslog over UDP.
- Flow/IPFIX: export directly from core/router/firewall to UDP `2055` on this collector, or keep using `jsonl` when an upstream normalizer already exists.
- Baseline mode keeps only the direct Data Prepper path enabled so the stack can boot with fewer moving parts.
- Streaming mode remains available by starting the `streaming` profile and pointing Vector to `./telemetry/vector/vector-edge.streaming.yaml`.
- When streaming mode is enabled, normalized batches are published by Vector into `xdr.norm.*`; a copy is also sent to `xdr.raw.*` for audit and replay.
- In both modes, Vector forwards the same events to Data Prepper HTTP pipelines to keep operational ingest active.

Production onboarding artifacts:
- compose override: `/home/workbench/code/apps/xdr-platform/docker-compose.prod-sources.yml`
- env example: `/home/workbench/code/apps/xdr-platform/.env.prod-sources.example`
- rsyslog example: `/home/workbench/code/apps/xdr-platform/telemetry/examples/rsyslog/forward-dhcp-dns.conf`
- validation script: `/home/workbench/code/apps/xdr-platform/telemetry/ops/validate_phase1_sources.py`

## Examples

Example input files are in:
- `examples/dhcp/isc-dhcpd.log`
- `examples/dhcp/windows-dhcp.csv`
- `examples/dns/bind-query.log`
- `examples/flow/flows.jsonl`
