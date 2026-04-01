# Relatorio LAB Baseline XDR 2026-03-17

Data: `2026-03-17`  
Snapshot base: `laboratorio/evidencias/20260317_132223`  
Modo: `read-only`

## 1. Objetivo

Atualizar a baseline operacional do `xdr-platform` com evidencias frescas de:

- dashboard de produto
- saude de telemetria
- cobertura 24h
- mistura `lab/prod`
- estado das fontes e pipelines

## 2. Resumo objetivo

### Dashboard

- `total_assets = 838`
- `total_monitors = 870`
- `total_identities = 1449`
- `active_identities = 1342`
- `online_assets_30m = 0`
- `assets_with_signal_24h = 0`
- `total_alerts = 4`

### Saude operacional

- `healthy_sources = 0`
- `stale_sources = 0`
- `offline_sources = 0`
- `legacy_hidden_count = 11`
- `last_ingest_at = 2026-03-17T16:22:21Z`

### Cobertura 24h

- `coverage_pct = 0.0%`
- `observed_assets_total = 14`
- `observed_assets_with_signal_24h = 0`
- `unclassified_assets = 521`
- `classified_by_cidr_count = 317`
- `classified_by_sensor_map_count = 0`
- `classified_by_source_system_count = 0`

## 3. Leitura tecnica

1. O inventario continua cheio, mas a operacao `prod` nao recebe sinal recente.
2. A pagina operacional esconde `11` fontes legadas/offline; por isso o KPI fica em zero em vez de explicitar degradacao.
3. O modelo observed-first continua residual (`14` ativos observados).
4. O problema principal nao e renderizacao da UI. O problema e ausencia de coleta nova.

## 4. Mistura lab/prod

Observacoes:

- `lab = 61036`
- `prod = 2211`

Eventos:

- `flow/lab = 20346`
- `flow/prod = 723`
- `endpoint/prod = 2`
- `suricata/prod = 3`
- `zeek/prod = 1`

Conclusao:

- o volume historico continua majoritariamente em `lab`;
- `prod` esta quase sem pulsacao;
- os KPIs executivos nao mudam porque a janela operacional real esta vazia.

## 5. Fontes vistas em auditoria

A chamada `GET /telemetry/sources?environment=prod&view=audit` mostra `11` fontes offline, incluindo:

- `dns-edge-01`
- `dhcp-edge-01`
- `dns-prod-edge-01`
- `dhcp-prod-edge-01`
- `flow-prod-edge-01`
- `endpoint-agent-01`
- `core-sensor-01` (`flow`, `zeek`, `suricata`)

## 6. Implicacao para as telas

- `Command Center` e `Assets` estao tecnicamente coerentes com o contrato "inventario global + operacao prod".
- Ainda assim, o usuario percebe estagnacao porque a operacao prod esta parada.
- `Identities` continua sem base AD real; isso nao muda com a baseline.

## 7. Proximo uso desta baseline

Usar esta rodada como linha zero para comparar as PoCs em `laboratorio/pocs/`.
