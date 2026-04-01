# Assessment XDR Platform: AD, Asset Monitoring e Network Discovery

Data: `2026-03-17`  
Escopo: `xdr-platform` end-to-end  
Metodo: leitura de codigo, execucao local do stack, consultas API, consultas SQL read-only, baseline de laboratorio e benchmark tecnico com documentacao oficial

## 1. Sumario executivo

O `xdr-platform` nao esta falhando por um unico bug. Ele esta parado num ponto estrutural incoerente:

1. O produto promete monitoramento de Active Directory, mas nao existe conector LDAP/AD implementado no backend. O job `run_ldap_sync` e placeholder.
2. A descoberta real hoje e basicamente `GLPI + DHCP/DNS/Flow`. O repositorio nao entrega uma trilha operacional completa para `endpoint`, `sysmon`, `wazuh`, `snmp`, `zeek` ou `suricata`, apesar de schemas, KPIs e telas sugerirem isso.
3. O inventario canonico esta preenchido (`838` ativos), mas a operacao `prod` esta congelada: `0` ativos com sinal em 24h, `0` online em 30m e `11` fontes historicas escondidas da view operacional por serem legadas/offline.
4. O modelo de dados foi adiantado em relacao a coleta. Existem tabelas canonicas para observacao, endpoint inventory, network inventory, identity links e attachments, mas quase todas estao vazias ou sem produtor real.
5. A UX continua prometendo mais do que a base suporta. A pagina de identidades se vende como monitoramento AD, mas os campos AD estao vazios na base atual.
6. A correlacao de chamados/incidentes e fraca: existem `4052` tickets GLPI, mas `asset_id`, `requester_identity_id` e `category` estao zerados/nulos, inviabilizando raiz de causa automatica.
7. A pagina de telemetria mostra zero fontes na visao operacional, mas a visao de auditoria mostra claramente as fontes offline. Isso mascara degradacao e reduz a capacidade de diagnostico.
8. Ha ruido operacional no inventario, com ativos de teste/manual misturados ao produto.
9. O scan engine tambem e placeholder. Um scan recente aparece como `completed`, porem com `0` hosts, o que reforca que descoberta ativa ainda nao e caminho confiavel.
10. Existe um risco de governanca adicional: arquivos `.env` versionados contem configuracoes sensiveis e referencias operacionais reais.

Diagnostico final: a aplicacao hoje funciona como um front para inventario GLPI com uma camada parcial de observacoes de rede. Ela ainda nao e uma plataforma XDR/AD/data-driven consistente.

## 2. Base de evidencia usada

### Runtime e banco

- API local em `http://localhost:8099/api/v1`
- Stack local em `frontend:5173`, `backend:8099`, `db:5432`, `opensearch:9200`
- Snapshot read-only gerado em `laboratorio/evidencias/20260317_132223`

### Evidencias de laboratorio

- `laboratorio/evidencias/20260317_132223/api_dashboard.json`
- `laboratorio/evidencias/20260317_132223/api_telemetry_status.json`
- `laboratorio/evidencias/20260317_132223/api_telemetry_coverage.json`
- `laboratorio/evidencias/20260317_132223/db_observation_counts_by_source_and_environment.csv`
- `laboratorio/evidencias/20260317_132223/db_event_counts_by_source_and_environment.csv`
- `laboratorio/evidencias/20260317_132223/db_asset_source_breakdown.csv`
- `laboratorio/evidencias/20260317_132223/db_asset_discovery_method_breakdown.csv`

### Arquivos do codigo relevantes

- `backend/app/workers/arq_worker.py`
- `backend/app/workers/scheduler.py`
- `backend/app/services/glpi_service.py`
- `backend/app/services/telemetry_service.py`
- `backend/app/services/identity_service.py`
- `backend/app/services/identity_canonical_service.py`
- `backend/app/services/correlation_service.py`
- `backend/app/services/asset_service.py`
- `backend/app/api/v1/dashboard.py`
- `backend/app/api/v1/assets.py`
- `backend/app/api/v1/telemetry.py`
- `frontend/src/pages/CommandCenter.tsx`
- `frontend/src/pages/Assets.tsx`
- `frontend/src/pages/Identities.tsx`
- `frontend/src/pages/Telemetry.tsx`
- `frontend/src/pages/Correlation.tsx`

## 3. Estado atual em numeros

### Produto e cobertura

- `xdr_asset = 838`
- `xdr_identity = 2621` linhas brutas, `1449` identidades canonicas no dashboard, `1342` canonicas ativas
- `xdr_event = 21075`
- `xdr_alert = 8` linhas, `4` alertas pendentes no dashboard
- `xdr_asset_observation = 63247`
- `xdr_observed_asset = 14`
- `xdr_observed_asset_link = 14`

### Operacao prod no snapshot de 2026-03-17

- `online_assets_30m = 0`
- `assets_with_signal_24h = 0`
- `coverage_pct_24h = 0.0%`
- `healthy_sources = 0`
- `stale_sources = 0`
- `offline_sources = 0`
- `legacy_hidden_count = 11`

### Historico de observacoes

- `lab`: `61036` observacoes
- `prod`: `2211` observacoes

Por fonte:

- `dhcp/prod = 744`
- `dns/prod = 746`
- `flow/prod = 721`

### Historico de eventos

- `flow/lab = 20346`
- `flow/prod = 723`
- `endpoint/prod = 2`
- `suricata/prod = 3`
- `zeek/prod = 1`

Ultimo evento em `prod`:

- `endpoint`: `2026-03-15 04:21:34+00`
- `suricata`: `2026-03-15 04:48:27+00`
- `zeek`: `2026-03-15 04:21:34+00`
- `flow`: `2026-03-15 22:33:53+00`

Conclusao objetiva: a operacao `prod` esta congelada desde `2026-03-15/16`, embora o inventario continue cheio.

## 4. Coleta de dados (data ingestion)

### 4.1 Active Directory

Falha principal: nao ha ingestao AD.

Evidencia:

- `backend/app/workers/arq_worker.py` define `run_ldap_sync`, mas a funcao apenas loga que o conector ainda nao foi construido.
- Nao existe conector LDAP/AD versionado nem endpoint de ingestao dedicado para identidades do dominio.

Impacto:

- `last_logon_timestamp`, `dn`, `bad_pwd_count`, `pwd_last_set`, `account_expires`, `logon_workstation` e campos similares existem no modelo, mas nao recebem fonte primaria.
- A pagina de identidades e os alertas AD dependem de campos que hoje sao, na pratica, nulos ou inferidos de poucos eventos.

Medicao na base:

- `with_last_logon = 0`
- `with_dn = 0`
- `with_bad_pwd = 0`

Resultado: o produto promete AD sem coletar AD.

### 4.2 Descoberta de ativos e dispositivos

Coleta real versionada hoje:

- GLPI sync
- observacoes `dhcp`, `dns`, `flow`

Coleta nao materializada ou incompleta:

- scan ativo (`run_scan_job` tambem e placeholder)
- endpoint inventory (`xdr_asset_inventory_endpoint = 0`)
- network inventory (`xdr_asset_inventory_network = 0`)
- identity observation (`xdr_identity_observation = 0`)
- asset identity link canonico (`xdr_asset_identity_link = 0`)
- network attachments (`xdr_network_attachment = 0`)

Inventario efetivo:

- `829` ativos com `source = glpi_dtic`
- `9` ativos vindos de observacao/manual

Discovery methods:

- `(null) = 520`
- `observation_flow = 287`
- `observation_dhcp = 28`
- `observation_dns = 2`
- `asset_hunter_webhook = 1`

Leitura tecnica:

- O XDR nao esta descobrindo a rede de forma abrangente.
- Ele esta predominantemente replicando GLPI e complementando com observacoes de rede esparsas.
- Dispositivos como impressoras, TVs, APs, switches e IoT dependem de uma trilha SNMP/CLI/API que nao existe de forma operacional neste repo.

### 4.3 Telemetria e pipelines

O backend tem modelos e metricas para:

- `endpoint`
- `flow`
- `zeek`
- `suricata`

Mas os coletores versionados em `telemetry/collectors` sao essencialmente:

- DHCP
- DNS
- Flow

Ou seja: ha uma discrepancia entre contrato e implementacao.

Pipelines atuais:

- `endpoint`, `flow`, `obs_dhcp`, `obs_dns`, `obs_flow`, `suricata`, `zeek`

Todos com `last_batch_read = 0` na rodada atual. Os `lag_seconds` estao acima de 130k-216k segundos. Isso e assinatura clara de pipeline parada, sem consumo novo.
## 5. Modelagem e qualidade dos dados

### 5.1 Modelo a frente da coleta

O modelo de observacao foi bem desenhado em abstracao, mas quase sem produtores:

- `xdr_asset_observation`: populada
- `xdr_observed_asset`: populada minimamente
- `xdr_observed_asset_link`: populada minimamente
- `xdr_asset_identifier`: sem uso relevante no assessment
- `xdr_asset_identity_link`: zerada
- `xdr_identity_observation`: zerada
- `xdr_asset_inventory_glpi`: zerada
- `xdr_asset_inventory_endpoint`: zerada
- `xdr_asset_inventory_network`: zerada

Isso significa que a plataforma tem schema para um futuro melhor do que o sistema realmente entrega hoje.

### 5.2 Qualidade e proveniencia

Problemas observados:

1. Mistura historica de `lab` e `prod`.
2. `classification_basis` vazio em `63130` observacoes; apenas `107` observacoes marcadas como `payload`.
3. `unclassified_assets = 521` no report de cobertura.
4. O inventario tem ativos de teste/manual misturados ao produto:
   - `test-probe-live`
   - `test-probe-now`
   - `asset-manual-pulse`
   - `asset-manual-01`
   - `asset-manual-02`
   - `test-probe-device`
5. `43` ativos sem IP.
6. `8` ativos sem fabricante.

### 5.3 Duplicidade de modelo de correlacao

Hoje coexistem dois modelos:

- legado: `xdr_correlation`
- canonico novo: `xdr_asset_identity_link`

Estado atual:

- `xdr_correlation = 757` linhas (`739` assets, `554` identities)
- `xdr_asset_identity_link = 0`

Consequencia:

- A UX de correlacao e busca depende do legado.
- O modelo novo nao entrou em producao.
- Ha custo cognitivo e tecnico dobrado.

## 6. Eventos, AD e seguranca

### 6.1 O que existe hoje

Regras implementadas no `alert_service`:

- `account_lockout`
- `failed_logon_spike`
- `bruteforce_then_success`
- `beaconing_basic`
- `ioc_communication`
- `endpoint_heartbeat_lost`
- `telemetry_clock_skew`

Problema: essas regras pressupoem eventos que quase nao existem na base.

Top event types reais:

- `flow_observation = 21069`
- `ioc_communication = 3`
- `logon_success = 2`
- `protocol_observation = 1`

Nao ha massa operacional para:

- falhas de senha por usuario por dia
- frequencia invalida consistente
- trilha temporal AD confiavel
- bloqueio de conta baseado em eventos recentes

### 6.2 Linha do tempo por usuario

Hoje a plataforma so consegue oferecer uma timeline parcial se houver:

- evento em `xdr_event` com `subject_id`
- ativo associado por `glpi_user/contact`

O que falta para uma timeline AD operacional:

- ingestao LDAP/AD para atributos de conta
- ingestao Windows Security log para `4624`, `4625`, `4740`, `4723`, `4724`, `4648`, `4768`, `4769`, `4771`, `4776`
- ligacao canonica entre usuario, host e evento
- retencao e agregados diarios por usuario

### 6.3 Recomendacao para AD/security

Separar claramente duas trilhas:

1. `AD state`:
   - usuarios
   - grupos
   - OUs
   - atributos de senha
   - ultimo logon
   - lockout

2. `AD/Windows events`:
   - Security Event Log
   - Sysmon
   - eventos por DC e por endpoint

Sem isso, o modulo de identidades continuara mais cosmetico do que operacional.

## 7. Incidentes e chamados

A correlacao com GLPI e insuficiente para analise de causa raiz.

Medicao:

- `xdr_ticket = 4052`
- `linked_asset = 0`
- `linked_requester = 0`
- `solved = 2128`
- `category = null` em `4052`

Buckets heuristicas por titulo:

- `auth = 717`
- `network = 157`
- `device = 124`
- `other = 3054`

Diagnostico:

- O historico de chamados esta carregado, mas sem vinculacao relacional util.
- Isso impede responder perguntas como:
  - quais usuarios com falha de senha geraram chamados?
  - quais dispositivos geram mais incidentes?
  - quais segmentos tem maior recorrencia de rede?

Recomendacao:

- preencher `requester_identity_id`
- preencher `asset_id`
- normalizar `category`
- criar enriquecimento NLP leve dos titulos/descricoes para buckets operacionais

## 8. Revisao funcional da plataforma

### 8.1 O que tem valor

- `Command Center`: bom como resumo executivo, se os dados forem verdadeiros.
- `Assets`: inventario canonico util, mas hoje com forte dependencia do GLPI.
- `Telemetry`: pagina mais honesta da aplicacao, porque mostra o problema operacional.
- `Search`: funcionalidade simples e util para navegar ativos/identidades.

### 8.2 O que esta mal implementado ou superprometido

- `Identities`: o subtitulo diz "Monitoramento de identidades AD", mas nao existe trilha AD real.
- `Correlation`: a pagina depende do modelo legado `xdr_correlation`, nao do canonico novo.
- `Scan`: o produto expoe scan, mas o worker de scan e placeholder.
- `Alerts`: parece um SOC console, mas o volume e a atualidade dos eventos nao sustentam essa narrativa.

### 8.3 Candidatos a simplificacao

Curto prazo:

- remover ou rebaixar o discurso de "monitoramento AD" para "identidades canonicas baseadas em GLPI + eventos observados", ate existir conector AD.
- esconder ou rotular explicitamente features em estado experimental:
  - scan engine
  - correlacao canonica nova
  - inventarios endpoint/network ainda vazios

## 9. UX/UI e organizacao

### 9.1 Problemas de clareza

1. O menu lateral ainda posiciona tudo no mesmo nivel de maturidade:
   - assets
   - identidades
   - SOC
   - correlacao
   - diagnostico

   Isso e falso operacionalmente.

2. A view operacional de telemetria mostra `0` fontes, enquanto a view de auditoria mostra `11` fontes offline. O usuario nao entende que ha degradacao historica escondida.

3. A pagina de identidades usa linguagem AD sem sustentacao de dados.

4. Varias strings apresentam problema de encoding/mojibake no codigo-fonte renderizado em inspecao textual (`CorrelaÃ§Ã£o`, `InventÃ¡rio`, etc.). Mesmo quando o browser local mascara parte disso, o problema existe no material fonte.

### 9.2 Redesenho recomendado

Reorganizar em tres camadas:

1. `Operacao`
   - Command Center
   - Assets
   - Identities
   - Service Desk Insights

2. `Deteccao`
   - Alerts
   - User Timelines
   - Device Timelines
   - Detection Coverage

3. `Diagnostico`
   - Telemetry
   - Pipelines
   - Source Health
   - Context Map
   - Scan Jobs (experimental)

### 9.3 Dashboards operacionais sugeridos

- `Seguranca de identidades`
  - top usuarios por `4625`
  - contas bloqueadas
  - usuarios com sucesso apos varias falhas
  - contas sem logon ha >90 dias

- `Saude de endpoints`
  - endpoints sem heartbeat
  - endpoints sem inventario recente
  - antivirus desativado
  - SO desatualizado

- `Descoberta e cobertura`
  - ativos fora do GLPI mas vistos na rede
  - ativos do GLPI sem sinal em 24h/7d
  - dispositivos SNMP desconhecidos
  - sub-redes sem coverage

- `Service desk`
  - chamados por bucket
  - recorrencia por ativo
  - recorrencia por usuario
  - backlog por segmento/site
## 10. Observabilidade e monitoramento

### 10.1 KPIs que faltam

Hoje os KPIs principais estao presos ao inventario e a um conceito binario de online/offline. Faltam KPIs de qualidade operacional:

- ingest freshness por fonte e por pipeline
- percentil de lag por fonte
- cobertura por subnet/site/tenant
- quantidade de ativos com IP valido vs sem IP operacional
- quantidade de ativos observados sem inventario
- quantidade de tickets vinculados vs nao vinculados
- completude de atributos AD por identidade

### 10.2 Alertas proativos recomendados

- `pipeline_stopped`: sem novos docs por `N` minutos e `last_batch_read = 0`
- `source_hidden_but_offline`: fontes escondidas da view operacional acima do limiar
- `inventory_without_operational_signal`: ativo critico sem sinal em 24h e sem ticket aberto
- `unknown_segment_growth`: crescimento do bucket `unknown`
- `identity_data_stale`: ultimo refresh LDAP acima do SLA
- `ticket_linkage_regression`: ingestao de chamados sem `asset_id` ou `requester_identity_id`

## 11. Benchmark tecnico de tecnologias candidatas

### 11.1 Criterios

- cobertura de coleta
- profundidade de dados
- integracao com o stack atual
- custo de operacao
- aderencia a AD, endpoint, rede e telemetria
- confiabilidade para operar como fonte primaria

### 11.2 Matriz resumida

| Tecnologia | Papel principal | Pontos fortes | Limites | Fit para o caso |
| --- | --- | --- | --- | --- |
| Nmap | discovery baseline | descoberta rapida L3/L4, NSE para descoberta, bom para sweep inicial | nao entrega historico, usuario, software ou AD sozinho | Alto como baseline e validacao |
| GLPI Agent | extensao do ecossistema GLPI | network discovery/inventory e remote inventory no ecossistema ja existente | continua centrado em inventario/CMDB, nao resolve eventos de seguranca | Alto como ganho incremental |
| Open-AudIT | inventario agentless | usa Nmap, SNMP, WMI, SSH, coleta hardware/software/configuracao | stack separado e manutencao propria | Alto para inventario rapido e profundo |
| Netdisco | gestao de dispositivos de rede | coleta MAC/IP por SNMP/CLI/APIs, bom para switches/APs/roteadores | foco em rede, nao em endpoint/AD | Alto para camada de rede |
| Wazuh + Sysmon | endpoint security + inventario | inventario, usuarios/grupos, processos, servicos, Windows event channels, Sysmon | maior custo operacional que GLPI puro | Muito alto para AD/security |
| osquery | inventario consultavel de endpoint | queries agendadas, multiplataforma, alta flexibilidade | nao faz descoberta de rede sozinho | Medio/alto como complemento |
| Zeek | NDR e logs de rede de alta fidelidade | analise passiva rica, logs de sessao/aplicacao | nao substitui IDS assinatura nem inventario | Muito alto para telemetria de rede |
| Suricata | IDS/NDR assinatura e metadata | Eve JSON, alertas e correlacao por `flow_id` | precisa pipeline e tuning | Muito alto para deteccao |
| ntopng | visibilidade de fluxos e trafego | flow collection, historico, hosts, SNMP, alertas, API | nao e CMDB nem AD | Alto para observabilidade de rede |

### 11.3 Recomendacao objetiva

Arquitetura-alvo recomendada:

1. `GLPI` continua como CMDB/ITSM.
2. `GLPI Agent` ou `Open-AudIT` entra como trilha de inventario/discovery agentless mais profunda.
3. `Wazuh + Sysmon` entra para Windows/AD/security events e inventario de endpoint.
4. `Netdisco` cobre camada de switches, APs, roteadores e tabelas MAC/IP.
5. `Zeek + Suricata + ntopng` cobrem rede passiva, deteccao e visibilidade de fluxos.
6. O `xdr-platform` deve virar camada de consolidacao/analytics, nao coletor improvisado de todas as fontes.

## 12. Fontes oficiais usadas no benchmark

- Nmap Host Discovery: https://nmap.org/book/man-host-discovery.html
- Nmap NSE discovery category: https://nmap.org/nsedoc/categories/discovery.html
- Wazuh system inventory: https://documentation.wazuh.com/current/user-manual/capabilities/system-inventory/index.html
- Wazuh Windows log collection: https://documentation.wazuh.com/current/user-manual/capabilities/log-data-collection/configuration.html
- Wazuh agent overview: https://documentation.wazuh.com/current/getting-started/components/wazuh-agent.html
- osquery deployment/configuration: https://osquery.readthedocs.io/en/stable/deployment/configuration/
- Zeek overview: https://docs.zeek.org/en/current/about.html
- Suricata Eve JSON: https://docs.suricata.io/en/latest/output/eve/eve-json-format.html
- ntopng docs: https://www.ntop.org/guides/ntopng/
- Netdisco overview: https://netdisco.org/
- Open-AudIT repository/README: https://github.com/Opmantek/open-audit
- GLPI Agent docs/downloads: https://glpi-agent.readthedocs.io/en/stable/

Inferencia explicitada:

- As capacidades especificas de `network discovery`, `network inventory` e `remote inventory` do GLPI Agent foram inferidas da documentacao oficial do projeto e dos sumarios das paginas/artefatos oficiais retornados pela busca, porque as paginas HTML especificas nao abriram corretamente no navegador de pesquisa.

## 13. Recomendacoes estrategicas

### Curto prazo (0-30 dias)

1. Parar de vender `Identities` como modulo AD enquanto nao houver conector LDAP/AD real.
2. Expor degradacao de fontes legadas/offline na pagina operacional, sem esconder as `11` fontes historicas.
3. Limpar ativos de teste/manual do inventario de produto ou marca-los explicitamente.
4. Congelar novos schemas aspiracionais sem produtor real.
5. Proteger e retirar `.env` sensiveis do repositorio versionado.
6. Vincular tickets a `asset_id` e `requester_identity_id`.

### Medio prazo (30-90 dias)

1. Implementar trilha AD real:
   - LDAP state sync
   - Windows Security event collection
   - Sysmon
2. Escolher e validar stack de inventario/discovery:
   - `GLPI Agent` ou `Open-AudIT`
   - `Netdisco` para rede
3. Migrar a UX para maturidade real dos modulos.
4. Consolidar correlacao num unico modelo canonico.
### Longo prazo (90+ dias)

1. Transformar o `xdr-platform` em camada de consolidacao e analise.
2. Materializar historicos por usuario, ativo, subnet, site e tenant.
3. Implementar scorecards operacionais, deteccoes e service desk insights com proveniencia total.

## 14. Roadmap evolutivo sugerido

### Fase A - Honestidade operacional

- corrigir mensagens, banners e dashboards
- expor freshness e degradacao reais
- remover narrativa XDR completa onde ainda nao existe

### Fase B - Coleta autoritativa

- AD + Windows events
- inventario/discovery agentless/agent-based
- rede passiva e dispositivos de infraestrutura

### Fase C - Consolidacao canonica

- unificar link models
- ligar chamados a ativos/identidades
- ligar observacoes a inventario e timeline

### Fase D - Analise orientada a decisao

- scorecards
- anomalias
- tendencia
- causa raiz
- playbooks operacionais

## 15. Conclusao

O `xdr-platform` ainda nao pode ser tratado como plataforma XDR madura para AD, ativos e descoberta de rede. Hoje ele funciona como:

- inventario GLPI com cobertura alta de cadastro;
- camada parcial de observacao DHCP/DNS/Flow;
- telemetria congelada em `prod`;
- UI que superestima a maturidade dos dados.

O caminho correto nao e adicionar mais cards. E restabelecer contrato entre:

- fonte primaria,
- modelo canonico,
- pipeline,
- KPI,
- tela.

Sem isso, a aplicacao continuara "mudando de interface" enquanto os dados permanecem iguais.
