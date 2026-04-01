# Phase 1 Prod Source Onboarding

Objetivo: sair do `lab` e ligar fontes reais de `DHCP`, `DNS` e `Flow/IPFIX` no coletor de borda do XDR, sem depender do replay.

## Escopo desta fase

- `DHCP` via syslog UDP ou arquivo montado.
- `DNS` via syslog UDP ou query log montado.
- `Flow/IPFIX` via export UDP do core/firewall/roteador.
- Ambiente operacional esperado: `environment=prod`.

## O que ja esta pronto no produto

- listener UDP de `DHCP` em `5514/udp`
- listener UDP de `DNS` em `5515/udp`
- listener UDP de `Flow/IPFIX` em `2055/udp`
- pipelines Data Prepper e indices OpenSearch
- workers de ingestao e matching canonico
- modo de leitura `operational|audit` para fontes
- deteccao de `clock_skew` em heartbeat
- APIs de validacao:
  - `/api/v1/telemetry/status`
  - `/api/v1/telemetry/sources`
  - `/api/v1/telemetry/coverage`
  - `/api/v1/telemetry/pipeline-metrics`

## Arquivos de apoio no repo

- env base de producao: [`.env.prod-sources.example`](/home/workbench/code/apps/xdr-platform/.env.prod-sources.example)
- compose override para producao: [`docker-compose.prod-sources.yml`](/home/workbench/code/apps/xdr-platform/docker-compose.prod-sources.yml)
- exemplo de rsyslog: [`forward-dhcp-dns.conf`](/home/workbench/code/apps/xdr-platform/telemetry/examples/rsyslog/forward-dhcp-dns.conf)
- validador rapido: [`validate_phase1_sources.py`](/home/workbench/code/apps/xdr-platform/telemetry/ops/validate_phase1_sources.py)

## Subida do coletor em modo prod

1. Criar `.env.prod` a partir do exemplo e ajustar `tenant/site/segment/sensor_id`.
   - preencher `OBSERVATION_CONTEXT_MAP` para mapear `sensor_id/source_system -> site/segment`.
2. Subir a stack com:

```powershell
docker compose -f .\docker-compose.yml -f .\docker-compose.prod-sources.yml --env-file .\.env.prod up -d backend arq-worker telemetry-collector
```

3. Confirmar portas expostas no host:
   - `2055/udp`
   - `5514/udp`
   - `5515/udp`

## Ligacao das fontes reais

### DHCP

Opcoes:
- encaminhar syslog do servidor DHCP para `5514/udp`
- montar arquivo de log/audit no coletor

Dados minimos que queremos preservar:
- `client ip`
- `client mac`
- `hostname`
- `lease state`
- `server_ip`
- `relay_ip`
- `timestamp`

### DNS

Opcoes:
- encaminhar query log via syslog para `5515/udp`
- montar query log BIND/Unbound/Windows DNS

Dados minimos:
- `client_ip`
- `query_name`
- `record_type`
- `timestamp`

### Flow/IPFIX

Apontar export do core, firewall ou roteadores para `2055/udp`.

Dados minimos:
- `src_ip`
- `dst_ip`
- `src_port`
- `dst_port`
- `protocol`
- `bytes`
- `timestamp`

## Validacao operacional

### API

```powershell
python .\telemetry\ops\validate_phase1_sources.py --api-base http://localhost:8099/api/v1 --environment prod
```

```powershell
curl "http://localhost:8099/api/v1/telemetry/sources?environment=prod&view=operational"
curl "http://localhost:8099/api/v1/telemetry/sources?environment=prod&view=audit"
```

### Criterios de aceite iniciais

- `opensearch_reachable=true`
- `dataprepper_reachable=true`
- pelo menos `3 healthy_sources` apos ligar `DHCP`, `DNS` e `Flow`
- `coverage_pct` subindo acima do baseline anterior
- `assets_with_signal_24h` crescendo sem replay

### Criterios de aceite de 24h

- `healthy_sources >= 3` sustentado
- `last_batch_error = 0` nos pipelines ativos
- `total_created` crescendo em `obs_dhcp`, `obs_dns`, `obs_flow`
- `dashboard.online_assets` e `telemetry.coverage` coerentes entre si

## Descoberta ativa controlada (preparacao)

Quando `SCAN_ENGINE_ENABLED=true`, a API de scans aplica:
- allowlist de alvo via `SCAN_ALLOWED_TARGETS`
- janela de manutencao UTC via `SCAN_MAINTENANCE_WINDOW_UTC`
- limite por hora via `SCAN_RATE_LIMIT_PER_HOUR`

Defaults recomendados:
- `SCAN_ALLOWED_TARGETS=10.72.0.0/16`
- `SCAN_MAINTENANCE_WINDOW_UTC=00:00-06:00`
- `SCAN_RATE_LIMIT_PER_HOUR=4`

## Leitura correta dos indicadores

- `healthy/stale/offline` em `telemetry/status` fala de `heartbeat` de fonte.
- `online/offline/no_telemetry` em `assets/dashboard` fala de sinal por ativo.
- `coverage_pct` mede ativos com algum sinal nas ultimas 24h.
- `pipeline error` historico nao invalida operacao se `last_batch_error=0` e `last_success_at` for recente.

## Riscos conhecidos desta fase

- hostname duplicado e IP reaproveitado ainda podem gerar `ambiguous` no matching
- `coverage_pct` nao sobe para 100% sem fontes complementares como `SNMP`, `Wazuh` e `Sysmon`
- esta fase descobre presenca e comportamento de rede; inventario profundo por equipamento vem nas fases seguintes
