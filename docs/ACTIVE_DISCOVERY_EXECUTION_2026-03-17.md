# Active Discovery Execution - 2026-03-17

## Objective
Turn Command Center into a truthful operational screen backed by real active discovery, instead of static canonical inventory inherited mostly from GLPI.

## Problem Confirmed
The screen was not wrong in rendering terms, but it was wrong as a product contract:
- `Ativos` and `Monitores` were derived from canonical inventory tables, mostly GLPI-backed.
- operational discovery pipelines were not producing enough current evidence to justify a live discovery reading.
- an initial containerized `nmap` execution path produced false positives because Docker NAT made the subnet appear fully alive.

## Correction Applied
### 1. Scan execution moved out of the container network
Active scans now run through an external runner on the WSL host network instead of inside the backend container.

Why:
- container `nmap` returned false positives on `10.72.16.0/24`
- host-network `ping` and TCP-probe validation matched actual reachability

### 2. Dashboard contract was expanded
The screen now separates:
- canonical inventory
- operational discovery
- active scan results from the last 24 hours

### 3. False-positive data was invalidated
Rows created by the invalid container-based scan were removed from `xdr_db` and the affected job was marked as failed with explicit invalidation metadata.

## Runtime Evidence
### API snapshot
From `GET /api/v1/dashboard`:
- `total_assets = 935`
- `glpi_assets = 829`
- `non_glpi_assets = 106`
- `online_assets_30m = 454`
- `assets_with_signal_24h = 454`
- `observed_assets_24h = 1227`
- `asset_observations_24h = 207280+` (value keeps moving while ingestion is active)
- `collectors_with_signal_24h = 3`
- `scan_jobs_24h = 3`
- `scan_alive_hosts_24h = 398`
- `scan_new_assets_24h = 105`
- `operational_health.healthy_sources = 3`
- `operational_health.stale_sources = 0`
- `operational_health.offline_sources = 0`

### Active scan jobs validated
- `job #3` - `10.72.16.0/30`
  - `alive_hosts = 2`
- `job #4` - `10.72.16.0/24`
  - `alive_hosts = 108`
- `job #5` - `10.72.16.0/22`
  - `alive_hosts = 288`
  - `new canonical assets created = 105`

### UI evidence
Real browser validation on `http://localhost:5173/` confirmed rendering of:
- `Ativos canonicos = 935`
- `Online prod (30m) = 454`
- `Dispositivos observados 24h = 1227`
- `Scans executados 24h = 3`
- `Novos ativos via scan 24h = 105`
- recent scan target `10.72.16.0/22` with `288` alive hosts

Screenshot:
- `\\wsl.localhost\NVIDIA-Workbench\home\workbench\code\apps\output\playwright\xdr-command-center-live-2026-03-17.png`

## What This Solves
- the screen is no longer frozen around GLPI-only semantics
- active discovery now changes the product numbers in a measurable way
- the platform now creates canonical assets from controlled network scans
- the operational block reflects real discovery volume rather than static legacy counts

## What This Does Not Solve Yet
- monitors still come from registered inventory, not from network scan
- this is host discovery and canonical asset creation, not full deep fingerprinting of every device class
- Zeek, Suricata, endpoint, SNMP and richer network-device enrichment are still separate waves
- full network coverage still depends on expanding target ranges and collector breadth deliberately

## Operational Rule Going Forward
Use the Command Center in this interpretation:
- `Inventario Canonico`: consolidated product registry
- `Descoberta Operacional`: live evidence of current collection
- `Varreduras Recentes`: controlled active discovery with explicit scope and result history

## Recommended Next Steps
1. Expand safe scan coverage from `10.72.16.0/22` to the approved internal ranges.
2. Add SNMP, WMI, LDAP and network-device enrichment on top of the newly discovered canonical assets.
3. Introduce subnet-level views and scan scheduling policy so discovery becomes continuous and governed.
