# KPI Contract v1 — XDR Platform

## Objetivo
Contrato unico para leitura operacional das telas `Command Center`, `SOC Console` e `Telemetria`, evitando divergencia de formula, fonte e janela.

## Regras de Status
- `online_status` (ativo): baseado em telemetria por ativo.
  - `online`: ultimo sinal `<= 30 min`
  - `offline`: ultimo sinal `> 30 min`
  - `no_telemetry`: sem historico de sinal
- `source_status` (fonte/sensor): baseado em heartbeat.
  - `healthy`: `last_seen <= 30 min`
  - `stale`: `30 < last_seen <= 90 min`
  - `offline`: `last_seen > 90 min`

## Matriz de KPI
| Superficie | KPI/Campo | Formula | Fonte principal | Janela |
|---|---|---|---|---|
| Command Center | `online_assets` | contagem de ativos com `online_status=online` | `xdr_asset` + `xdr_event` + `xdr_observed_session` + `xdr_scan_result` | 30 min |
| Command Center | `total_alerts` | alertas pendentes em `prod` | `xdr_alert` | tempo real |
| Command Center | `active_identities` | identidades canonicas ativas | `xdr_identity` (agregacao por username) | tempo real |
| SOC Console | lista default | alertas pendentes em `prod` | `GET /api/v1/alerts` | tempo real |
| SOC Console | `evidence_refs` | eventos correlacionados por janela do alerta | `xdr_event` | `created_at -2h` ate `+10m` |
| Telemetria | `last_batch_*` | ultimo ciclo de ingestao | `xdr_telemetry_pipeline_state` | ultimo tick |
| Telemetria | `total_*` | acumulado historico desde bootstrap | `xdr_telemetry_pipeline_state` | historico |
| Telemetria | `coverage_pct` | `assets_with_signal_24h / total_assets * 100` | `xdr_asset` + `xdr_event` | 24h |

## Interpretação Operacional
- `total_error` alto com `last_batch_error=0` indica erro historico, nao erro corrente.
- `last_success_at` recente + `last_batch_created=0` significa pipeline vivo sem eventos novos.
- `online_assets` pode ser baixo mesmo com pipelines saudaveis se o matching `event -> asset` estiver incompleto.

## API de Referencia
- `GET /api/v1/dashboard`
- `GET /api/v1/alerts`
- `GET /api/v1/telemetry/status`
- `GET /api/v1/telemetry/sources`
- `GET /api/v1/telemetry/pipeline-metrics`
- `GET /api/v1/telemetry/coverage`
