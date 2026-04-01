# Relatório LAB — Coleta de Rede e Cobertura Real

Data: **2026-03-16**  
Escopo: **análise e levantamento somente leitura** (sem alteração de produção)  
Snapshot base: `laboratorio/evidencias/20260316_032224`

## 1) Objetivo da rodada

Mapear com precisão:

- quais dados o XDR está coletando de fato hoje;
- quais dados não está coletando;
- por que os cards ficam com os mesmos valores por horas;
- qual a diferença entre "ativos inventariados (~800)" e "ativos realmente observados".

## 2) Evidências coletadas

Arquivos principais desta rodada:

- `laboratorio/evidencias/20260316_032224/api_dashboard.json`
- `laboratorio/evidencias/20260316_032224/api_telemetry_coverage.json`
- `laboratorio/evidencias/20260316_032224/api_telemetry_status.json`
- `laboratorio/evidencias/20260316_032224/api_telemetry_sources.json`
- `laboratorio/evidencias/20260316_032224/api_telemetry_pipeline_metrics.json`
- `laboratorio/evidencias/20260316_032224/db_asset_totals.csv`
- `laboratorio/evidencias/20260316_032224/db_asset_ip_quality.csv`
- `laboratorio/evidencias/20260316_032224/db_observation_counts_by_source.csv`
- `laboratorio/evidencias/20260316_032224/db_observation_counts_by_source_and_environment.csv`
- `laboratorio/evidencias/20260316_032224/db_observation_signal_windows.csv`
- `laboratorio/evidencias/20260316_032224/db_event_counts_by_source_and_environment.csv`
- `laboratorio/evidencias/20260316_032224/db_assets_with_signal_24h_prod.csv`
- `laboratorio/evidencias/20260316_032224/db_monitor_overview.csv`
- `laboratorio/evidencias/20260316_032224/db_context_map_rules.csv`

## 3) Estado atual (números objetivos)

### Dashboard/API (produção)

- `total_assets=838`
- `total_monitors=864`
- `assets_with_signal_24h=318`
- `online_assets_30m=0`
- `coverage_24h=37.9%`
- `unclassified_assets=498`

### Saúde das fontes (view operacional)

- `healthy_sources=0`
- `offline_sources=2` (dns e dhcp)
- `clock_skew_sources=0`
- `legacy_hidden_count=9`

### Banco (inventário e observação)

- `xdr_asset`: `838` ativos totais
- `xdr_asset` com origem GLPI: `829`
- ativos com marca de observação: `317`
- ativos sem IPv4 operacional (`ip vazio ou fe80`): `495`
- qualidade de IP:
  - `ipv4_valid=343`
  - `ipv6_link_local(fe80)=452`
  - `ip_empty=43`

## 4) O que estamos coletando de fato

### Observações por fonte (total histórico no banco)

- `dhcp`: `21089` observações, `339` entidades distintas
- `dns`: `21091` observações, `341` entidades distintas
- `flow`: `21067` observações, `316` entidades distintas
- observações sem vínculo de ativo: `0` (pipeline está vinculando em `asset_id`)

### Separação LAB x PROD (crítico para interpretação)

Observações em `xdr_asset_observation`:

- `dhcp/lab=20345` vs `dhcp/prod=744`
- `dns/lab=20345` vs `dns/prod=746`
- `flow/lab=20346` vs `flow/prod=721`

Eventos em `xdr_event`:

- `flow/lab=20346` vs `flow/prod=723`
- endpoint/suricata/zeek em `prod` praticamente sem eventos recentes de 24h

Conclusão operacional:

- o volume grande visto no banco é majoritariamente **LAB histórico**;
- no escopo **prod**, o volume novo é baixo e intermitente.

## 5) Por que os cards parecem “travados”

1. O KPI `online_assets_30m` usa janela de 30 minutos.  
   Sem evento novo nesse intervalo, o valor fica `0`.

2. As fontes operacionais estão `offline` (`dns-edge-01`, `dhcp-edge-01`) e sem documentos novos recentes.

3. `coverage_24h` está ancorado na base de inventário (`838`), não no tráfego bruto:
   - com `318` ativos com sinal em 24h, a cobertura fica `37.9%`.

4. Existe mistura histórica de dados de LAB e PROD no banco; quando a API é chamada com `environment=prod`, grande parte do histórico não entra no KPI.

5. Quase 60% do inventário não tem IPv4 operacional (`495/838`), elevando `unclassified_assets` e impedindo classificação robusta por contexto/CIDR.

## 6) Comparação com a referência “~800 ativos”

Base de referência descrita: **~800 ativos**  
Base atual medida: **838 ativos**

- Não houve expansão real para “coleta infinita de tudo da rede”.
- O sistema permanece predominantemente inventário-dependente (GLPI = 829/838).
- O modelo observed-first existe, mas o `xdr_observed_asset` está em `14` entradas e todas já vinculadas a inventário (`observed_without_inventory_link=0`).

## 7) Ideia de equipamentos visualizados nesta rodada

Amostra de ativos com sinal em 24h (`db_assets_with_signal_24h_prod.csv`):

- `test-probe-live (10.0.99.212)`  
- `test-probe-now (10.0.99.211)`  
- `asset-manual-pulse (10.72.99.30)`  
- `ws-sc-pp-391603 (10.72.28.91)`  
- `ws-cm-ca-383350 (10.72.77.76)`  
- `ws-gg-pp-395245 (10.72.17.100)`  
- `cc-ca-nb2204842 (10.72.16.188)`

Observação:

- os primeiros itens da lista incluem ativos de teste/manual anteriores, misturados ao inventário real.

## 8) O que não estamos conseguindo coletar hoje

- Tráfego contínuo real de `flow/dhcp/dns` em produção com cadência estável.
- Cobertura de ativos sem IPv4 válido no inventário atual.
- Descoberta ativa massiva (scan engine ainda não foi validado como caminho principal nesta rodada).
- Segmentação ampla além de `core/unknown` (context map ainda pequeno para produção inteira).

## 9) Diagnóstico consolidado do bloqueio

O gargalo principal **não é parser** nem endpoint de API.  
O gargalo é operacional e de base:

- pouca entrada nova de fontes reais em produção;
- inventário com baixa qualidade de IP para classificação;
- mistura LAB/PROD exigindo filtro estrito para KPI operacional.

Resultado: a UI atualiza (pisca/refresh), mas os números não mudam porque não entram sinais novos suficientes no recorte operacional (`prod`, janelas 30m/24h).

## 10) Próximos passos de estudo (LAB, sem tocar produção)

1. Rodar snapshots sequenciais de 15 em 15 minutos por 24h no LAB para confirmar taxa real de entrada por fonte.
2. Medir delta de documentos por índice (`xdr-flow-*`, `xdr-dhcp-*`, `xdr-dns-*`) e correlacionar com `minutes_since_last_new_doc`.
3. Separar explicitamente ativos de teste/manual no relatório de cobertura (classe `manual-*`).
4. Simular cenário de alta ingestão contínua no LAB para estimar impacto real em `coverage_24h` sem depender de GLPI.
5. Produzir uma matriz “coletável vs não coletável hoje” por fonte e por tipo de ativo (com e sem IP).
