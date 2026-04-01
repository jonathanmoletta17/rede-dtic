# Levantamento Profundo de Consistencia e Coleta — XDR Platform

Data: 2026-03-15

## Objetivo
Consolidar, em um unico documento, como o XDR Platform funciona hoje de ponta a ponta, quais dados realmente entram, como eles sao transformados em KPI/telas, quais inconsistencias existem na construcao atual e quais tecnologias/abordagens fazem sentido para evoluir a cobertura com confiabilidade.

Este documento foi produzido a partir de:
- leitura do codigo backend/frontend/telemetria;
- consulta direta ao Postgres local do XDR;
- consulta direta ao MySQL GLPI `dtic` e `sis`;
- validacao dos endpoints em execucao;
- consulta de documentacao oficial das tecnologias envolvidas.

## Resumo Executivo
- O numero de `830 assets` nao esta travado: ele reflete exatamente a definicao atual de coleta, que hoje importa apenas `glpi_computers` do tenant `dtic` (`829`) e mantem `1` ativo legado de `asset_hunter_webhook`.
- O numero de `864 monitores` nao representa "estado atual de monitores na rede". Hoje o sistema conta linhas acumuladas em `xdr_monitor`, sem reconcilicao por origem/estado atual e sem chave externa do monitor GLPI.
- O numero de `online` e telemetria, nao inventario. No estado atual, a regra operacional resulta em `0 online`, `829 no_telemetry` e `1 offline`.
- O SOC atual esta mostrando eventos reais do banco local, mas esses eventos vieram de amostras/laboratorio. Existe script no repo enviando exatamente os mesmos dados hoje vistos na tela.
- O matching telemetrico atual ainda permite associacao errada de evento a asset quando existe hostname duplicado. Esse e o principal motivo de incoerencia operacional no SOC.
- A origem GLPI tem mais informacao do que o XDR consome hoje: alem de computadores, o tenant `dtic` ja tem `81 printers`, `132 networkequipments`, `424 peripherals`, `86 phones`, historico em `glpi_logs`, softwares, portas, inventario recente e campos adicionais ainda nao persistidos.

## 1. Stack Atual

### Backend
- FastAPI 0.115
- SQLAlchemy 2.0 async
- asyncpg
- aiomysql
- Alembic
- Pydantic 2
- Redis 5
- arq
- APScheduler
- httpx

### Frontend
- React 19
- React Router 7
- Vite 6
- Tailwind 4
- TypeScript 5.7
- lucide-react
- Recharts

### Telemetria
- OpenSearch 2.17.1
- Data Prepper 2.9.0

### Deploy local atual
- Docker Compose com `backend`, `arq-worker`, `frontend`, `db`, `redis`, `opensearch`, `data-prepper`

## 2. Fluxo Funcional Atual

### 2.1 Inventario GLPI
Agendamento:
- `backend/app/workers/scheduler.py`
- job `glpi_sync_tick` a cada 4 horas

Execucao:
- `backend/app/workers/arq_worker.py`
- job `run_glpi_sync`

Servico:
- `backend/app/services/glpi_service.py`

Conector:
- `backend/app/connectors/glpi_mysql.py`

Etapas hoje implementadas:
1. entidades
2. localizacoes
3. identidades GLPI
4. computadores
5. interfaces e IPs
6. tickets
7. monitores
8. softwares

Classes de ativo realmente ingeridas hoje:
- apenas `glpi_computers`

Classes existentes na origem e ignoradas pelo sync atual:
- `glpi_printers`
- `glpi_networkequipments`
- `glpi_peripherals`
- `glpi_phones`

### 2.2 Correlacao
Servico:
- `backend/app/services/correlation_service.py`

Definicao atual:
- correlacao exata por `tenant + username` contra `asset.glpi_user` ou `asset.contact`

Importante:
- cobertura de correlacao do dashboard nao mede telemetria;
- mede ligacao de inventario entre `xdr_identity` e `xdr_asset`.

### 2.3 Telemetria
Pipeline:
- `telemetry/dataprepper/pipelines.yaml`

Entradas atuais no Data Prepper:
- HTTP `/flow` porta 2021
- HTTP `/zeek` porta 2022
- HTTP `/suricata` porta 2023
- HTTP `/endpoint` porta 2024

Indices OpenSearch:
- `xdr-flow-*`
- `xdr-nsm-*`
- `xdr-endpoint-*`

Ingest worker:
- `backend/app/services/telemetry_service.py`
- `backend/app/workers/scheduler.py`
- tick a cada 60s

Persistencia final:
- `xdr_event`
- `xdr_observed_session`
- `xdr_telemetry_source_heartbeat`
- `xdr_telemetry_pipeline_state`

### 2.4 Dashboard / SOC / Telemetria
APIs:
- `backend/app/api/v1/dashboard.py`
- `backend/app/api/v1/alerts.py`
- `backend/app/api/v1/telemetry.py`

Telas:
- `frontend/src/pages/CommandCenter.tsx`
- `frontend/src/pages/Alerts.tsx`
- `frontend/src/pages/Telemetry.tsx`

Refresh:
- as telas fazem reload silencioso a cada 60s;
- o numero nao muda porque a base nao esta recebendo novos dados relevantes ou porque a definicao do KPI nao corresponde ao que se espera semanticamente.

## 3. Fotografia Real das Origens

### 3.1 GLPI `dtic`
Contagens medidas diretamente no MySQL:

| Classe | Quantidade |
|---|---:|
| computadores ativos | 829 |
| usuarios nao deletados | 1322 |
| usuarios ativos | 831 |
| vinculos de monitor | 936 |
| vinculos de monitor em computadores ativos | 862 |
| printers ativas | 81 |
| networkequipments ativos | 132 |
| peripherals ativos | 424 |
| phones ativos | 86 |
| tickets nao deletados | 12725 |
| links ticket-computer | 317 |
| logs historicos (`glpi_logs`) | 273427 |
| computadores com historico em `glpi_logs` | 472 |

Profundidade de inventario disponivel em `dtic`:
- computadores com usuario responsavel: 750
- computadores com `contact`: 814
- computadores com localizacao: 182
- computadores com fabricante: 829
- computadores com modelo: 829
- computadores com `last_inventory_update`: 827
- network ports em computadores ativos: 2140
- network ports com IP associado: 1023
- software links: 231703
- ativos com software instalado: 827
- linhas de antivirus: 1435
- computadores com antivirus: 798

### 3.2 GLPI `sis`
Contagens medidas diretamente no MySQL:

| Classe | Quantidade |
|---|---:|
| computadores ativos | 0 |
| usuarios nao deletados | 1121 |
| usuarios ativos | 1120 |
| vinculos de monitor | 0 |
| printers ativas | 0 |
| networkequipments ativos | 0 |
| peripherals ativos | 0 |
| phones ativos | 0 |
| tickets nao deletados | 6889 |
| logs historicos (`glpi_logs`) | 13168 |

Leitura operacional:
- `sis` hoje alimenta identidades e tickets;
- `sis` nao alimenta ativos no estado atual da origem.

## 4. Fotografia Real do Banco XDR

### 4.1 Inventario persistido
Contagens locais:

| Tabela/Indicador | Quantidade |
|---|---:|
| `xdr_asset` | 830 |
| `xdr_monitor` | 864 |
| assets distintos com monitor | 504 |
| `xdr_asset_interface` | 4269 |
| `xdr_asset_interface_ip` | 1987 |
| `xdr_software` | 182019 |
| ativos com software | 827 |
| `xdr_ticket` | 4000 |

Composicao de `xdr_asset`:
- `glpi_dtic|dtic = 829`
- `null|null = 1`

Leitura operacional:
- nao existe hoje ingestao de ativos `sis`;
- existe `1` ativo legado fora do GLPI.

### 4.2 Qualidade de preenchimento do inventario local
Em `xdr_asset`:
- com IP: 789
- com `glpi_user`: 750
- com `contact`: 814
- com fabricante: 830
- com OS: 828
- com storage: 827
- com antivirus: 790
- com subnet: 0

Impacto:
- o relatorio por segmento/VLAN hoje cai todo em `unknown`;
- a cobertura por segmento nao e tecnicamente confiavel ainda.

### 4.3 Identidades
Contagens locais:
- linhas fisicas em `xdr_identity`: 2621
- usernames canonicos: 1449
- usernames duplicados entre tenants: 1172
- identidades canonicas ativas: 1343

Exemplo validado:
- `jonathan-moletta` existe em `dtic` e `sis`
- `jonathan-moletta-t2` tambem permanece separado por definicao do proprio username

### 4.4 Correlacao
Contagens locais:
- `xdr_correlation`: 739
- identidades distintas correlacionadas: 542
- assets distintos correlacionados: 739
- ativos sem correlacao: 91
- identidades brutas ativas sem correlacao: 1901

Regras materializadas:
- `exact_username_glpi_user_or_contact_match`: 731
- `exact_username_match`: 8

Leitura operacional:
- `asset_coverage_pct=89.0` do dashboard e cobertura de inventario/correlacao, nao cobertura telemetrica.

### 4.5 Telemetria
Contagens locais:
- `xdr_event`: 8
- `xdr_observed_session`: 4
- `xdr_alert`: 5
- alertas pendentes `prod`: 3
- heartbeats em `xdr_telemetry_source_heartbeat`: 6

Estado operacional calculado:
- `online = 0`
- `offline = 1`
- `no_telemetry = 829`

Cobertura 24h:
- `assets_with_signal_24h = 1`
- `coverage_pct = 0.1%`

## 5. Inconsistencias Confirmadas

### 5.1 `830 assets` nao representa "todos os ativos da rede"
Causa:
- o sync atual ingere apenas `glpi_computers`;
- nao ha ingestao de `networkequipments`, `printers`, `peripherals` e `phones`.

Consequencia:
- o produto hoje mede essencialmente estacoes/servidores inventariados no GLPI DTIC, nao a rede inteira.

### 5.2 `864 monitores` e KPI semanticamente incorreto
Causa:
- `dashboard` conta `count(xdr_monitor.id)`;
- `glpi_service.sync_tenant()` insere monitores de forma acumulativa por `(asset_id, serial, product_code)`;
- a model `Monitor` nao possui `tenant`, `glpi_monitor_id` nem reconciliacao de estado atual.

Consequencia:
- o numero pode refletir historico acumulado, monitor trocado, duplicidade ou residuo de sync;
- nao serve como KPI de "monitores atuais em operacao".

### 5.3 Tickets estao truncados por desenho
Causa:
- `fetch_tickets(limit=2000)` em `glpi_mysql.py`
- `glpi_service.py` sincroniza no maximo `2000` tickets por tenant

Realidade:
- `dtic` tem `12725` tickets nao deletados
- `sis` tem `6889`
- localmente, `xdr_ticket` tem `4000` (`2000 dtic + 2000 sis`)

Consequencia:
- `xdr_ticket` nao representa o universo real de tickets;
- qualquer analise historica de ticket esta artificialmente limitada.

### 5.4 O SOC atual esta povoado por dados de amostra
Origem encontrada:
- `telemetry/examples/send_sample_events.sh`

Esse script envia explicitamente:
- asset `cc-pc-ws1655946`
- identity `jonathan-moletta`
- sensor `endpoint-agent-01`
- IOC `104.26.10.78`
- IOC `1.1.1.1`

Consequencia:
- os alertas atuais sao reais no banco local, mas nao representam cobertura operacional da rede;
- representam uma trilha de laboratorio/teste.

### 5.5 Telemetria mistura semantica de lab e prod
Fato observado:
- os eventos em OpenSearch nao trazem `environment`;
- o backend normaliza ausencia de `environment` para `prod`.

Consequencia:
- amostras/lab entram como producao por default;
- isso contamina `SOC`, `telemetry/status`, `telemetry/coverage` e `dashboard`.

### 5.6 Matching telemetrico de asset ainda e inseguro
Codigo atual:
- `_resolve_asset_id()` em `backend/app/services/telemetry_service.py`
- resolve primeiro por `Asset.name`/`Asset.hostname`, com `limit(1)`

Problema observado:
- existem `6` grupos de hostname duplicado em `xdr_asset`
- `cc-pc-ws1655946` existe duas vezes:
  - `id=420`, `glpi_id=608`, `ip=10.72.16.207`, `glpi_user=wagner-mengue`
  - `id=11288`, `glpi_id=802`, `ip=10.72.16.214`, `glpi_user=jonathan-moletta`

Os eventos de `jonathan-moletta` com `src_ip=10.72.16.214` foram persistidos com `asset_id=420`, que e o asset errado.

Consequencia:
- SOC pode mostrar user, asset e tenant inconsistentes;
- `online_status` e `coverage` tambem podem ser calculados sobre o asset incorreto.

### 5.7 Eventos persistidos nao sao re-resolvidos
Fato observado:
- todos os 8 eventos atuais estao com `identity_id=840` (`tenant=sis`)
- mas o `raw_data.tenant` do evento e `dtic`
- hoje o codigo de `_resolve_identity_id()` prioriza tenant do evento, mas os eventos persistidos ficaram com o vinculo antigo

Consequencia:
- corrigir apenas o codigo nao corrige o historico ja salvo;
- e necessario replay/backfill ou rotina explicita de recanonicalizacao.

### 5.8 `online` e baixo porque nao existe coleta real continua
Hoje:
- os heartbeats antigos ja sairam da janela de 30 minutos;
- todos os `source_status` estao `offline`;
- `dashboard.online_assets = 0`.

Consequencia:
- o sistema nao esta "sem atualizar";
- ele esta corretamente informando ausencia de sinal recente.

### 5.9 `pipeline total_error` alto nao significa erro corrente
Estado atual das APIs:
- `last_batch_error = 0`
- `last_success_at` recente
- `last_batch_created = 0`

Leitura:
- o pipeline esta vivo, mas sem dados novos;
- o erro mostrado e historico acumulado desde bootstrap.

### 5.10 Existe pelo menos um documento invalido em OpenSearch
No indice `xdr-flow-telemetry` foi encontrado 1 documento contendo apenas:
- `source_type = flow`

Consequencia:
- ha sujeira de ingestao/teste nos indices;
- isso ajuda a distorcer leitura de parse/read historicos.

## 6. O Que o GLPI Ja Tem e o XDR Ainda Nao Usa

### 6.1 Campos de `glpi_computers` ainda ignorados
Disponiveis na origem:
- `otherserial`
- `contact_num`
- `users_id_tech`
- `groups_id_tech`
- `comment`
- `computermodels_id`
- `states_id`
- `uuid`
- `date_creation`
- `last_inventory_update`

### 6.2 Network port metadata ignorado
Tabela `glpi_networkports` exposta na origem:
- `ifmtu`
- `ifspeed`
- `ifinternalstatus`
- `ifconnectionstatus`
- `iflastchange`
- `ifinbytes`
- `ifinerrors`
- `ifoutbytes`
- `ifouterrors`
- `ifstatus`
- `ifdescr`
- `ifalias`
- `portduplex`
- `trunk`
- `lastup`

Valor potencial:
- estado de porta
- taxa/contador
- alias/descricao
- ultimo up/down

### 6.3 Antivirus ainda subaproveitado
Tabela `glpi_computerantiviruses` exposta na origem:
- `antivirus_version`
- `signature_version`
- `is_active`
- `is_uptodate`
- `date_expiration`

Hoje o XDR so persiste:
- `has_antivirus`
- `antivirus_name`
- `antivirus_is_active`

### 6.4 Monitor ainda subaproveitado
Tabela `glpi_monitors` exposta na origem:
- `otherserial`
- `size`
- `have_hdmi`
- `have_displayport`
- `have_dvi`
- `have_pivot`
- `states_id`
- `locations_id`
- `users_id`

Hoje o XDR so persiste:
- `serial`
- `manufacturer`
- `product_code`

### 6.5 Equipamentos de rede e impressoras ainda fora do modelo operacional
`glpi_networkequipments` oferece:
- `ram`
- `serial`
- `otherserial`
- `locations_id`
- `networkequipmenttypes_id`
- `networkequipmentmodels_id`
- `manufacturers_id`
- `states_id`
- `sysdescr`
- `cpu`
- `uptime`
- `last_inventory_update`
- `snmpcredentials_id`

`glpi_printers` oferece:
- `serial`
- `otherserial`
- `memory_size`
- `have_wifi`
- `have_ethernet`
- `locations_id`
- `printertypes_id`
- `printermodels_id`
- `manufacturers_id`
- `states_id`
- `sysdescr`
- `last_pages_counter`
- `last_inventory_update`
- `snmpcredentials_id`

### 6.6 Historico GLPI ainda nao explorado
`glpi_logs` no tenant `dtic`:
- `273427` linhas
- `89719` eventos de `Computer`
- `74191` de `Software`
- `73222` de `SoftwareVersion`
- `3829` de `Monitor`

Valor potencial:
- timeline de mudancas de inventario
- analise de drift de software
- trocas de monitor/periferico
- auditoria de ownership/alteracao

## 7. Valor Operacional Real das Telas Hoje

### 7.1 Command Center
Serve hoje para:
- fotografia do inventario persistido;
- status agregado de correlacao;
- contagem de alertas pendentes;
- estado telemetrico recente.

Nao deve ser lido hoje como:
- cobertura real da rede inteira;
- disponibilidade real de endpoints sem telemetria operacional distribuida;
- KPI confiavel de monitor atual.

### 7.2 SOC Console
Serve hoje para:
- validar se o motor de regra cria, lista e resolve alertas;
- inspecionar o payload operacional de uma deteccao.

Nao deve ser lido hoje como:
- visao de incidentes reais da rede;
- console SOC de producao.

Motivo:
- eventos atuais vieram de amostras;
- ainda existe inconsistencia de matching `event -> asset` e `event -> identity`.

### 7.3 Telemetria
Serve hoje para:
- validar reachability de OpenSearch/Data Prepper;
- validar heartbeat de fontes conhecidas;
- validar se o worker de ingestao esta vivo;
- medir cobertura telemetrica real, que hoje e praticamente nula.

Nao deve ser lida hoje como:
- "pipeline falhou agora" apenas porque `total_error` e alto;
- "rede inteira esta offline";
- "so existe um equipamento ativo na rede".

O que ela realmente diz hoje:
- ha infraestrutura de telemetria rodando;
- nao ha coleta operacional ampla;
- o que entrou foi amostral/lab.

## 8. O Que e Necessario Para Cobrir 80% dos Ativos com Consistencia

### 8.1 Separar claramente os universos de ativo
Definicao recomendada:
- universo fase 1: `computers + networkequipments criticos`
- universo fase 2: `printers`
- universo fase 3: `peripherals/phones` se houver valor operacional

Motivo:
- hoje "asset" mistura inventario de computador com expectativa de rede inteira.

### 8.2 Corrigir a identidade operacional do asset
Necessario:
- chave deterministica por origem (`tenant + glpi_id`) para inventario;
- chave operacional separada para matching telemetrico;
- bucket explicito de conflito/ambiguidade quando hostname/IP nao resolvem unicamente.

### 8.3 Reconciliar monitores por estado atual
Necessario:
- adicionar `tenant`, `glpi_monitor_id`, `glpi_computer_id`, `last_glpi_sync`;
- distinguir `monitor_inventory_current` de `monitor_inventory_history`;
- dashboard parar de usar `count(xdr_monitor.id)` como se fosse estoque atual.

### 8.4 Corrigir truncamento e escopo de tickets
Necessario:
- parar de limitar `fetch_tickets()` a 2000 se a intencao for base historica;
- se a intencao for janela recente, o KPI deve explicitar isso.

### 8.5 Tornar telemetria realmente operacional
Necessario:
- coleta continua, nao amostral;
- segmentacao `lab/prod` obrigatoria no dado;
- replay/backfill dos eventos ja gravados com vinculacao incorreta.

### 8.6 Mapear segmento/site/subnet de forma real
Hoje:
- `subnet` esta vazio em 100% dos assets.

Necessario:
- popular subnet via GLPI/IP/interface;
- ou derivar segmento por tabela de rede/VLAN;
- so depois disso o KPI `by_segment` faz sentido.

## 9. Tecnologias e Abordagens para Coleta Real

### 9.1 Inventario de endpoint
O GLPI ja entrega um inventario rico de hardware/software, mas ele nao substitui telemetria operacional.

Abordagem recomendada:
- manter GLPI como inventario base;
- complementar com telemetria de endpoint para processo/logon/conexao/heartbeat.

### 9.2 Endpoint telemetry
Abordagem recomendada para Windows:
- Wazuh Agent + Sysmon

Valor:
- heartbeat
- logon/logoff
- processos
- conexoes de rede
- servicos
- portas
- software
- usuarios/grupos
- inventario de hardware/software

### 9.3 Network telemetry
Abordagem recomendada:
- NetFlow/IPFIX no core e borda para cobertura ampla
- Zeek em segmentos criticos para metadata L7
- Suricata em segmentos criticos para IDS/IOC

Papel de cada camada:
- NetFlow/IPFIX: cobertura horizontal, custo menor, bom para "quem falou com quem"
- Zeek: metadata rica de conexao/protocolo
- Suricata: deteccao, assinaturas, IOC, EVE JSON

### 9.4 Ingestao
Com a stack atual, as rotas mais consistentes sao:
- manter Data Prepper como camada central de entrada;
- usar fontes mais adequadas que o HTTP artesanal quando a coleta sair de laboratorio.

Abordagens possiveis dentro do Data Prepper:
- `http` para laboratorio e webhooks simples
- `file` para replay controlado
- `kafka` para bufferizacao desacoplada
- `otlp`/`otel_logs_source` quando houver OpenTelemetry Collector ou agentes OTLP

### 9.5 OpenTelemetry Collector
Papel recomendado:
- padronizar coleta de logs/metrics/traces quando houver agentes/ferramentas que falam OTLP;
- reduzir ingestao ad hoc via curl/json manual;
- rotear telemetria para Data Prepper/OpenSearch com contrato consistente.

## 10. Referencias Oficiais Relevantes

### GLPI
- Inventory FAQ: <https://help.glpi-project.org/faq/inventory>
- Computer inventory: <https://help.glpi-project.org/03_knowledgebase/inventory/computer_inventory/>

### OpenSearch / Data Prepper
- Sources overview: <https://docs.opensearch.org/latest/data-prepper/pipelines/configuration/sources/sources/>
- HTTP source: <https://docs.opensearch.org/latest/data-prepper/pipelines/configuration/sources/http/>
- File source: <https://docs.opensearch.org/latest/data-prepper/pipelines/configuration/sources/file/>
- Kafka source: <https://docs.opensearch.org/latest/data-prepper/pipelines/configuration/sources/kafka/>
- OTLP source: <https://docs.opensearch.org/latest/data-prepper/pipelines/configuration/sources/otlp-source/>
- Data Prepper monitoring: <https://docs.opensearch.org/docs/latest/data-prepper/managing-data-prepper/monitoring/>

### Zeek
- Zeek `conn.log`: <https://docs.zeek.org/en/v6.1.1/logs/conn.html>
- Zeek quickstart: <https://docs.zeek.org/en/master/quickstart.html>

### Suricata
- Suricata EVE JSON output: <https://docs.suricata.io/en/suricata-8.0.1/output/eve/eve-json-output.html>
- Suricata EVE schema: <https://docs.suricata.io/en/suricata-8.0.0/appendix/eve-schema.html>

### Wazuh
- System inventory capabilities: <https://documentation.wazuh.com/current/user-manual/capabilities/system-inventory/index.html>
- System inventory how it works: <https://documentation.wazuh.com/current/user-manual/capabilities/system-inventory/how-it-works.html>
- System inventory configuration: <https://documentation.wazuh.com/current/user-manual/capabilities/system-inventory/configuration.html>
- Log data collection / Sysmon: <https://documentation.wazuh.com/current/user-manual/capabilities/log-data-collection/configuration.html>

### Microsoft Sysmon
- Sysmon overview: <https://learn.microsoft.com/en-us/sysinternals/downloads/sysmon>
- Enable and configure Sysmon: <https://learn.microsoft.com/en-us/windows/security/operating-system-security/sysmon/how-to-enable-sysmon>

### NetFlow / IPFIX
- RFC 3954 NetFlow v9: <https://www.rfc-editor.org/rfc/rfc3954>
- RFC 7011 IPFIX: <https://www.rfc-editor.org/rfc/rfc7011>

## 11. Backlog Tecnico Priorizado a Partir do Levantamento

### P0 — Corrigir semantica e consistencia
1. Bloquear mistura `lab/prod` por default e exigir `environment` explicito em toda telemetria.
2. Corrigir matching de asset por chave deterministica e registrar conflitos de hostname/IP.
3. Reprocessar ou recanonicalizar eventos/alertas ja persistidos com vinculacao errada.
4. Redefinir KPI de monitores em `current` versus `history`.
5. Explicitar no produto que `asset_coverage_pct` e cobertura de correlacao, nao cobertura telemetrica.

### P1 — Expandir universo de inventario
6. Ingerir `glpi_networkequipments` no modelo operacional.
7. Ingerir `glpi_printers`.
8. Popular `subnet/segment/site` para que cobertura por segmento deixe de cair em `unknown`.
9. Enriquecer ativos com `model`, `otherserial`, `status`, `last_inventory_update`, campos de interface e antivirus.

### P1 — Corrigir truncamentos e historico
10. Refatorar sync de tickets para remover limitacao artificial ou assumir explicitamente janela recente.
11. Tornar sync de monitores idempotente por origem.
12. Explorar `glpi_logs` como trilha historica de mudanca de inventario.

### P2 — Telemetria real
13. Implantar coleta NetFlow/IPFIX de core/borda.
14. Implantar Zeek e Suricata nos segmentos criticos.
15. Implantar Wazuh Agent + Sysmon nas estacoes prioritarias.
16. Padronizar entrada via OTLP ou Kafka quando sair do modo laboratorio.

## 12. Conclusao
O XDR atual tem base tecnica suficiente para evoluir, mas hoje ele ainda e principalmente:
- um inventario GLPI de computadores;
- uma correlacao parcial por ownership GLPI;
- uma pipeline de telemetria funcional em modo laboratorio;
- um SOC demonstrativo, ainda nao operacional para a rede inteira.

O maior ganho de consistencia nao vira de redesign de tela. Vira de:
- corrigir semantica dos KPIs;
- alinhar modelo de ativo ao universo real monitorado;
- separar dado de teste de dado operacional;
- corrigir matching e replay historico;
- ampliar coleta real por endpoint e rede.
