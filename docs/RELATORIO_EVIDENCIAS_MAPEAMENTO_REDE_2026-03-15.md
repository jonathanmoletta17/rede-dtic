# Relatorio de Evidencias e Diagnostico - Mapeamento/Scan de Rede (Somente Analise)

Data de referencia: **2026-03-15**  
Escopo: **coleta de evidencias, testes de leitura e diagnostico**, sem alteracoes de codigo/configuracao.

## 1) Objetivo e metodo

Objetivo desta rodada: entender, com evidencias tecnicas ponta a ponta, o que esta impedindo o XDR Platform de mapear e escanear a rede de forma ampla, continua e detalhada.

Metodo executado:
- Snapshot de APIs operacionais (`dashboard`, `telemetry`, `alerts`, `coverage`, `sources`, `pipeline-metrics`).
- Snapshot de banco PostgreSQL (`xdr_db`) para inventario, observacoes, sessoes, eventos, alertas e contexto.
- Snapshot de OpenSearch para recencia real de documentos por fonte.
- Leitura de logs de `telemetry-collector` e `arq-worker`.
- Leitura de definicoes de codigo (coleta GLPI, ingestao de telemetria, calculo de KPI e refresh de UI).
- Validacao via script operacional `telemetry/ops/validate_phase1_sources.py`.

## 2) Estado operacional observado (evidencia objetiva)

### 2.1 Telemetria/API (ambiente `prod`, view `operational`)
- `telemetry/status`: `total_sources=3`, `healthy=0`, `stale=2`, `offline=1`, `clock_skew_sources=0`, `skew_alert_open_count=2`.
- `telemetry/sources`:
  - `dns:dns-prod-edge-01` => `quality_status=stale`, `minutes_since_last_new_doc~56-63`.
  - `dhcp:dhcp-prod-edge-01` => `quality_status=stale`, `minutes_since_last_new_doc~56-63`.
  - `flow:flow-prod-edge-01` => `quality_status=offline`.
- `telemetry/coverage`:
  - `total_assets=830`
  - `assets_with_signal_24h=311`
  - `coverage_pct=37.5`
  - `matching_conflicts=74`
  - `unclassified_assets=493`
  - `observed_assets_total=0` e `observed_only_assets=0`
  - `by_segment`: `core=311/337 (92.3%)`, `unknown=0/493`.
- `dashboard`:
  - `online_assets_30m=0`
  - `assets_with_signal_24h=311`
  - `total_assets=830`
  - `total_monitors=864`.

### 2.2 Coletor/worker/logs
- `telemetry-collector` registra ciclos continuos com `status=no_new_documents` para `flow`, `dhcp` e `dns`, com `live_received=0`, `live_sent=0`.
- `arq-worker` executa jobs normalmente, porem com:
  - `run_telemetry_ingest`: `created_events=0` no ciclo corrente.
  - `run_observation_ingest`: `created_observations=0` e predominancia de `duplicates` quando ha leitura.

### 2.3 OpenSearch (recencia por indice)
- `xdr-flow-telemetry`: `max @timestamp=2026-03-15T15:18:50Z`, `docs_last_hour=0`.
- `xdr-dhcp-telemetry`: `max @timestamp=2026-03-15T18:06:25Z`, `docs_last_hour=10`.
- `xdr-dns-telemetry`: `max @timestamp=2026-03-15T18:06:25Z`, `docs_last_hour=10`.

Leitura: nao ha fluxo continuo novo sustentado; `flow` esta efetivamente parado para operacao.

### 2.4 PostgreSQL (`xdr_db`)
- `xdr_asset`: `830` ativos.
- `xdr_monitor`: `864` monitores.
- Origem de ativos:
  - `glpi_dtic=829`
  - `prod-flow-netflow=1`.
- `xdr_asset_observation`:
  - total `63228` linhas
  - `dhcp=21082`, `dns=21082`, `flow=21064`.
- `match_status` em observacoes:
  - `dhcp`: `matched=21082`
  - `dns`: `matched=17974`, `ambiguous=3108`
  - `flow`: `matched=17882`, `ambiguous=3182`.
- `xdr_observed_asset=0` e `xdr_observed_asset_link(is_active)=0`.
- `xdr_event`:
  - `flow=21066` (ultimo em `15:18:50Z`)
  - `endpoint=2`, `suricata=3`, `zeek=1` (todos antigos).
- `xdr_observed_session=4` (ultima sessao antiga, `04:48:27Z`).
- `xdr_scan_job`: 1 job historico (`completed`), porem sem hosts descobertos (`alive_hosts=0` etc.).

### 2.5 Perfil do inventario e impacto direto no KPI
- Composicao de IP em `xdr_asset`:
  - IPv4 validos: `337`
  - IPv6 link-local (`fe80:*`): `452`
  - vazio: `41`.
- Sinal 24h por classe de IP:
  - IPv4: `310/337` com sinal
  - IPv6 link-local: `0/452`
  - vazio: `0/41`.

Conclusao direta: os `493` nao classificados e sem sinal concentram exatamente os ativos sem IPv4 util (IPv6 link-local + vazio).

## 3) Cadeia funcional atual (definicoes de codigo)

### 3.1 Coleta de ativos/monitores (GLPI)
- `backend/app/connectors/glpi_mysql.py`:
  - `fetch_computers()` le **apenas `glpi_computers` com `c.is_deleted=0`**.
  - `fetch_monitors()` le `glpi_computers_items` + `glpi_monitors` (`m.is_deleted=0`).
- `backend/app/services/glpi_service.py`:
  - Sync por tenant (`dtic`, `sis`) com upsert e chaves `tenant+glpi_id`.
  - Assets vem de `fetch_computers()`; monitores vem de vinculos com computador.
- Evidencia externa MySQL:
  - DTIC: `glpi_computers total=986`, `is_deleted=0 => 829`.
  - SIS: `glpi_computers total=0`.

Explica os totais:
- `830 ativos` = `829 GLPI DTIC nao deletados + 1 ativo de flow`.
- `864 monitores` reflete vinculos de monitor persistidos no XDR apos sync.

### 3.2 Telemetria e KPI
- Scheduler enfileira ingestoes de telemetria/observacao a cada `60s`.
- `telemetry_service.py` classifica fonte por heartbeat (`healthy/stale/offline`) + qualidade (`clock_skew`).
- `AssetOnlineStatusService` define `online_status` por janela de `30 min`.
- `get_coverage_report` calcula:
  - numerador: ativos com sinal em 24h
  - denominador: inventario atual (`xdr_asset`).

### 3.3 Scan de rede
- `backend/app/api/v1/scans.py`: criacao bloqueada se `SCAN_ENGINE_ENABLED=false`.
- `backend/app/workers/arq_worker.py`: `run_scan_job` ainda e placeholder.

Resultado: scan ativo continuo nao existe hoje como fonte de descoberta em producao.

## 4) Diagnostico consolidado (o que impede mapeamento completo)

### Bloqueadores primarios
1. **Ausencia de ingestao continua real nas fontes Phase 1**
- Coletor esta vivo, listeners abertos, mas sem trafego novo (`no_new_documents`).
- `flow` esta `offline`; `dns/dhcp` estao `stale`.

2. **Base de inventario dominada por dados GLPI incompletos para operacao de rede**
- Inventario atual carrega muitos ativos com `IP fe80` ou sem IP.
- Esses ativos nao geram cobertura por telemetria IP-based.

3. **Observed-first ainda nao materializado operacionalmente**
- Apesar da logica existir, `xdr_observed_asset` e `xdr_observed_asset_link` estao zerados.
- O sistema continua dependendo do `xdr_asset` legado para o KPI principal.

4. **Motor de scan ainda indisponivel**
- Pipeline de varredura de descoberta ativa permanece desativado e placeholder.

### Bloqueadores secundarios
1. `matching_conflicts=74` reduz qualidade da correlacao.
2. Alertas de `Telemetry Clock Skew` ainda abertos mesmo com fontes hoje em `stale`, gerando ruido operacional.
3. Segmentacao util limitada por falta de sinal para quase 60% do inventario.

## 5) Hipoteses testadas

### Hipotese A: "UI nao atualiza"
- **Refutada parcialmente**: a UI atualiza; o refresh de 60s ocorre sem reset total.
- Problema central e ausencia de dados novos, nao falha do polling.

### Hipotese B: "NTP ainda e causa primaria dos numeros travados"
- **Refutada para o estado atual**: `clock_skew_sources=0` no operacional.
- Ainda existe pendencia de governanca de alerta skew aberto, mas nao explica `coverage=37.5`.

### Hipotese C: "Cobertura baixa por falha de parse"
- **Refutada como causa principal**: parsers operam; o principal e falta de novos documentos.
- `total_error` historico existe, mas no ciclo recente `last_batch_error=0` para pipelines de observacao.

### Hipotese D: "Teto de cobertura esta limitado pelo perfil de IP do inventario"
- **Confirmada**: `493` ativos sem IPv4 util = `452 fe80 + 41 vazio`, com `0` sinal 24h.

## 6) Evidencias de definicao de produto (o que cada tela representa hoje)

1. **Command Center**
- `online_assets_30m`: ativos com telemetria em ate 30 min.
- `assets_with_signal_24h`: ativos com telemetria em 24h (no dashboard).
- Se fontes nao chegam, ambos estabilizam/caem.

2. **Telemetria**
- `status`: saude de fonte por heartbeat e qualidade.
- `pipeline-metrics`: counters de ingestao (historico + lote).
- `coverage`: KPI operacional sobre base de inventario atual.

3. **SOC Console**
- Lista alertas (`pendentes por padrao`), com metadados de evidencia.
- Se nao ha novos eventos relevantes, tende a manter itens antigos.

## 7) Lacunas para pesquisa futura (sem implementacao nesta rodada)

1. Confirmar caminho real de export em producao para `flow/dhcp/dns` (equipamentos -> listeners UDP -> Data Prepper).
2. Tratar inventario "sem IP operacional":
- normalizacao de IP primario por ativo (evitar `fe80` como valor principal),
- entrada de fontes adicionais de descoberta (DHCP leases atuais, ARP, SNMP, Wazuh inventory).
3. Decidir ativacao real do modelo observed-first para KPI:
- gerar entidade observada para trafego sem match de inventario,
- reconciliar depois com GLPI.
4. Definir politica de fechamento automatico dos alertas de skew ja resolvidos por condicao operacional.
5. Habilitar scan engine real (substituir placeholder) somente com janela e rate-limit aprovados.

## 8) Conclusao executiva

O bloqueio atual de "mapeamento completo" nao esta na renderizacao da interface.  
Esta na **alimentacao continua real das fontes** + **qualidade estrutural do inventario IP** + **ausencia de descoberta ativa operacional**.

Com o estado atual:
- KPI de cobertura fica naturalmente limitado em ~37.5% sobre base 830.
- `online_30m` tende a 0 sem fluxo novo.
- Sem resolver ingestao continua e enriquecimento de IP/contexto, nao ha caminho tecnico para `>=80%`.

---

### Apendice A - comandos executados (amostragem)
- `curl http://localhost:8099/api/v1/telemetry/status?environment=prod&view=operational`
- `curl http://localhost:8099/api/v1/telemetry/sources?environment=prod&view=operational`
- `curl http://localhost:8099/api/v1/telemetry/pipeline-metrics?environment=prod`
- `curl http://localhost:8099/api/v1/telemetry/coverage?environment=prod`
- `curl http://localhost:8099/api/v1/dashboard?environment=prod`
- `docker compose logs --tail=80 telemetry-collector`
- `docker compose logs --tail=80 arq-worker`
- `docker compose exec -T db psql -U xdr -d xdr_db ...`
- `python telemetry/ops/validate_phase1_sources.py --api-base http://localhost:8099/api/v1 --environment prod --view operational`

