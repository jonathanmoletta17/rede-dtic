# DDL Modelo Canônico de Observação v1

Data: 2026-03-15  
Escopo: fundação do modelo canônico de descoberta, observação e enrichment de ativos/identidades no XDR Platform.

## Objetivo
Esta revisão introduz a primeira camada persistente para separar:

- observação bruta/normalizada da rede e endpoint;
- identificadores canônicos do ativo;
- vínculos asset-identidade baseados em evidência;
- anexos de rede;
- enrichment especializado por fonte.

O modelo não substitui `xdr_asset` e `xdr_identity` nesta rodada. Ele passa a funcionar como malha de observação e enriquecimento ao redor das entidades já existentes.

## Artefatos de implementação
- Migration Alembic: [a81c58a1f9db_canonical_observation_foundation.py](/home/workbench/code/apps/xdr-platform/backend/alembic/versions/a81c58a1f9db_canonical_observation_foundation.py)
- Modelos ORM: [observation.py](/home/workbench/code/apps/xdr-platform/backend/app/models/observation.py)
- Contratos Pydantic: [observation.py](/home/workbench/code/apps/xdr-platform/backend/app/schemas/observation.py)

## Decisões estruturais
- `xdr_asset` continua sendo a entidade operacional principal neste ciclo.
- `xdr_asset_observation` e `xdr_identity_observation` guardam projeções normalizadas de sinais observados.
- O payload completo e histórico detalhado continuam pertencendo ao storage de telemetria primário, OpenSearch/Data Prepper. No Postgres ficam a projeção operacional e o `raw_ref`.
- Enrichment por origem foi separado em tabelas distintas para evitar colunas esparsas e semântica ambígua.
- Todas as tabelas novas são aditivas. Não há alteração destrutiva do modelo atual.

## Tabelas novas

### `xdr_asset_observation`
Camada central de observações de ativo oriundas de flow, DHCP, DNS, SNMP, endpoint ou control-plane.

Campos operacionais principais:
- `source_type`, `source_system`, `source_record_uid`
- `environment`, `tenant`, `site`, `segment`
- `observed_at`, `collector_id`, `sensor_id`
- `src_ip`, `dst_ip`, `src_port`, `dst_port`, `protocol`, `transport`, `action`
- `mac_address`, `hostname`, `fqdn`, `vlan`, `ssid`, `switch_name`, `switch_port`
- `asset_hint`, `identity_hint`
- `match_status`, `match_confidence`, `match_reason`
- `raw_ref`

Chaves e índices:
- unicidade lógica: `uq_asset_observation_source_record` em (`source_system`, `source_record_uid`)
- índices para consulta por tempo, contexto, IP, MAC, hostname, origem e status de matching

Uso esperado:
- staging operacional de observações antes e depois de matching
- trilha de cobertura e evidência para ativo
- auditoria de conflitos e observações órfãs

### `xdr_identity_observation`
Equivalente para observações de identidade e sessão.

Campos principais:
- `observed_username`, `observed_domain`, `observed_display_name`, `observed_email`
- `session_type`, `action`
- mesma malha de contexto, matching e `raw_ref` da tabela de asset

Chave:
- `uq_identity_observation_source_record`

Uso esperado:
- sinais de logon, processos, sessão observada, endpoint login, control-plane identity

### `xdr_asset_identifier`
Inventário de identificadores canônicos e históricos do ativo.

Tipos previstos:
- `mac`
- `ip`
- `hostname`
- `fqdn`
- `serial`
- `bios_serial`
- `asset_tag`
- `glpi_id`
- `agent_id`
- `sysname`

Campos principais:
- `identifier_type`
- `identifier_value_normalized`
- `source_type`, `source_system`
- `confidence_score`, `is_primary`, `is_active`
- `first_seen`, `last_seen`
- `metadata_json`

Chave:
- `uq_asset_identifier_asset_type_value_source`

Uso esperado:
- matching determinístico
- rastreabilidade de origem do identificador
- detecção de conflito e reuso indevido

### `xdr_asset_identity_link`
Relação asset-identidade derivada por evidência, não por cadastro manual.

Campos principais:
- `link_type`
- `source_type`, `source_system`
- `confidence_score`
- `evidence_count`
- `is_active`
- `first_seen`, `last_seen`

Chave:
- `uq_asset_identity_link_asset_identity_type_source`

Uso esperado:
- consolidar “quem usou qual ativo” por sinal real
- sustentar correlação operacional e score de confiança

### `xdr_network_attachment`
Anexo do ativo à malha física/lógica da rede.

Campos principais:
- `switch_asset_id`
- `switch_name`, `switch_port`
- `vlan`, `ssid`, `ap_name`, `controller_name`
- `ip`, `mac_address`
- `confidence_score`
- `first_seen`, `last_seen`

Chave:
- `uq_network_attachment_asset_source_path`

Uso esperado:
- responder “onde esse ativo foi visto”
- correlacionar VLAN, switch, porta e wireless

### `xdr_asset_inventory_glpi`
Snapshot especializado de enrichment GLPI.

Campos principais:
- `tenant`, `glpi_id`
- `entity_id`, `location_id`
- `assigned_user`, `contact`
- `status_id`, `os_name`, `manufacturer`, `model`
- `software_count`, `monitor_count`, `ticket_count`
- `last_glpi_sync`, `raw_ref`

Chaves:
- `uq_asset_inventory_glpi_tenant_glpi`
- `uq_asset_inventory_glpi_asset_tenant`

Uso esperado:
- GLPI passa a ser enrichment versionado e rastreável, não fonte primária de descoberta

### `xdr_asset_inventory_endpoint`
Snapshot especializado para inventário de endpoint.

Campos principais:
- `source_system`, `agent_id`
- `hostname`, `fqdn`
- `os_name`, `os_version`
- `manufacturer`, `model`, `serial`, `bios_serial`
- `cpu`, `ram_gb`, `storage_total`, `storage_free`
- `antivirus_name`, `antivirus_status`
- `software_count`
- `last_inventory_at`, `last_heartbeat_at`

Chaves:
- `uq_asset_inventory_endpoint_agent`
- `uq_asset_inventory_endpoint_asset_source`

Uso esperado:
- consolidar inventário de Wazuh/EDR/agent sem poluir `xdr_asset`

### `xdr_asset_inventory_network`
Snapshot especializado para inventário de rede, principalmente SNMP/control-plane.

Campos principais:
- `sysname`, `sysdescr`, `sysobjectid`, `syslocation`
- `serial`, `manufacturer`, `model`
- `interface_count`, `mac_table_entries`
- `last_snmp_poll_at`, `raw_ref`

Chave:
- `uq_asset_inventory_network_asset_source`

Uso esperado:
- network equipment, impressoras, APs, controladoras, switches, roteadores

## Estratégia de rollout do banco
1. Aplicar migration aditiva.
2. Não fazer backfill massivo no mesmo deployment da migration.
3. Introduzir workers por fonte escrevendo primeiro em observação e enrichment, sem mexer nos KPIs atuais.
4. Só depois ligar matching canônico e novos KPIs.

## Regras operacionais derivadas
- `source_record_uid` deve ser obrigatório para ingestões idempotentes de produção.
- quando a fonte não entregar identificador estável, o pipeline deve sintetizar um UID determinístico antes de persistir.
- `environment` precisa separar `prod` e `lab` desde a ingestão.
- qualquer matching ambíguo deve persistir `match_status='ambiguous'`, nunca first-match silencioso.

## O que esta migration não faz
- não migra `xdr_asset` para um novo modelo canônico físico;
- não substitui o sync GLPI;
- não move payload bruto para Postgres;
- não liga automaticamente ingestão por DHCP/DNS/Flow/SNMP/Wazuh/Sysmon.

Esses pontos entram nas próximas fases de implementação.
