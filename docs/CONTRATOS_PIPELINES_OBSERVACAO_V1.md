# Contratos de Ingestão dos Pipelines de Observação v1

Data: 2026-03-15  
Base de código: [observation.py](/home/workbench/code/apps/xdr-platform/backend/app/schemas/observation.py)

## Objetivo
Definir contratos internos estáveis para os novos pipelines de descoberta e observação. Estes contratos são a interface entre coletores/normalizadores e o backend XDR.

## Endpoints já materializados
- `POST /api/v1/ingestion/observations/flow`
- `POST /api/v1/ingestion/observations/dhcp`
- `POST /api/v1/ingestion/observations/dns`

Todos aceitam lista de eventos do respectivo contrato e retornam `ObservationBatchResult` com:
- `processed`
- `created`
- `duplicates`
- `matched`
- `ambiguous`
- `unresolved`
- `created_assets`
- `errors`

## Princípios
- Todo evento entra com envelope comum.
- Toda fonte precisa informar `environment`.
- `source_record_uid` é a chave de idempotência operacional.
- Quando houver payload bruto completo em OpenSearch, o Postgres guarda projeção operacional + `raw_ref`.
- Cada pipeline pode escrever em mais de uma tabela: observação, identificadores, vínculos, anexos de rede e inventário especializado.

## Envelope comum
Campos presentes em todos os contratos:

- `source_type`
- `source_system`
- `source_record_uid`
- `environment`
- `tenant`
- `site`
- `segment`
- `observed_at`
- `collector_id`
- `sensor_id`
- `raw_ref`

Semântica:
- `source_type`: tipo lógico da observação (`flow`, `dhcp`, `dns`, `snmp`, `wazuh`, `sysmon`, `control_plane`)
- `source_system`: produto/origem concreta (`opensearch-flow-core`, `infoblox-dhcp`, `wazuh-manager-01`, `sysmon-wef`)
- `source_record_uid`: identificador determinístico do evento/registro na origem
- `raw_ref`: referência para o documento completo ou evidência original

## Contratos por fonte

### 1. `FlowObservationIn`
Uso:
- tráfego observado por NetFlow/IPFIX ou pipeline flow normalizado

Campos específicos:
- `src_ip`, `dst_ip`
- `src_port`, `dst_port`
- `protocol`, `transport`, `action`
- `bytes_in`, `bytes_out`, `packets_in`, `packets_out`
- `asset_hint`, `identity_hint`
- `hostname`, `fqdn`, `mac_address`, `vlan`

Persistência esperada:
- `xdr_asset_observation`
- atualização de `xdr_asset_identifier` por IP/hostname/FQDN/MAC
- atualização de `last_telemetry_at` por ativo

Exemplo:
```json
{
  "source_type": "flow",
  "source_system": "core-netflow-dtic",
  "source_record_uid": "flow:dtic:1742011200:10.72.17.94:443:104.26.10.78:52144:tcp",
  "environment": "prod",
  "tenant": "dtic",
  "site": "cau",
  "segment": "core",
  "observed_at": "2026-03-15T05:10:00Z",
  "collector_id": "dataprepper-01",
  "sensor_id": "core-sensor-01",
  "src_ip": "10.72.17.94",
  "dst_ip": "104.26.10.78",
  "src_port": 52144,
  "dst_port": 443,
  "protocol": "tcp",
  "transport": "ipfix",
  "action": "allow",
  "bytes_in": 18432,
  "bytes_out": 9231,
  "packets_in": 22,
  "packets_out": 14,
  "hostname": "cc-pc-ws1655946",
  "raw_ref": {
    "index": "xdr-flow-2026.03.15",
    "document_id": "flow-abc-123"
  }
}
```

### 2. `DhcpLeaseObservationIn`
Uso:
- concessão, renovação, expiração ou liberação DHCP

Campos específicos:
- `server_ip`, `relay_ip`
- `ip`, `mac_address`
- `hostname`, `fqdn`
- `dhcp_client_id`, `vendor_class`
- `lease_state`
- `lease_start_at`, `lease_end_at`
- `asset_hint`

Persistência esperada:
- `xdr_asset_observation`
- `xdr_asset_identifier` por IP/MAC/hostname
- `xdr_network_attachment` quando houver contexto de relay/switch/VLAN enriquecido

Observação:
- DHCP é um dos sinais mais importantes para cobertura de ativos fora do GLPI.

### 3. `DnsObservationIn`
Uso:
- queries e respostas DNS que ajudem a inferir hostname, FQDN e atividade do ativo

Campos específicos:
- `client_ip`
- `query_name`
- `record_type`
- `response_ips`
- `canonical_name`
- `response_code`
- `ttl_seconds`
- `asset_hint`, `hostname`, `fqdn`

Persistência esperada:
- `xdr_asset_observation`
- `xdr_asset_identifier` por hostname/FQDN/IP

### 4. `SnmpObservationIn`
Uso:
- polling SNMP em rede para network equipment, impressoras, APs e outros dispositivos gerenciáveis

Campos específicos:
- `ip`, `mac_address`
- `sysname`, `sysdescr`, `sysobjectid`, `syslocation`
- `manufacturer`, `model`, `serial`
- `device_type_hint`
- `interface_count`, `mac_table_entries`
- `switch_port`, `vlan`
- `asset_hint`, `hostname`, `fqdn`

Persistência esperada:
- `xdr_asset_observation`
- `xdr_asset_inventory_network`
- `xdr_asset_identifier`
- `xdr_network_attachment`

### 5. `WazuhInventoryObservationIn`
Uso:
- inventário e heartbeat de endpoint gerenciado

Campos específicos:
- `agent_id`
- `hostname`, `fqdn`
- `ip_addresses`, `mac_addresses`
- `os_name`, `os_version`
- `manufacturer`, `model`, `serial`, `bios_serial`
- `cpu`, `ram_gb`, `storage_total`, `storage_free`
- `antivirus_name`, `antivirus_status`
- `software_count`
- `last_heartbeat_at`
- `asset_hint`, `identity_hint`

Persistência esperada:
- `xdr_asset_inventory_endpoint`
- `xdr_asset_identifier`
- `xdr_asset_observation` para heartbeat e presença

### 6. `SysmonObservationIn`
Uso:
- eventos de endpoint de alto valor correlacionáveis com ativo e identidade

Campos específicos:
- `event_id`
- `hostname`, `fqdn`
- `username`, `user_domain`
- `process_guid`, `image`, `parent_image`, `command_line`
- `src_ip`, `dst_ip`, `src_port`, `dst_port`
- `protocol`, `action`
- `logon_id`, `session_type`
- `asset_hint`, `identity_hint`

Persistência esperada:
- `xdr_identity_observation`
- `xdr_asset_observation`
- `xdr_asset_identity_link`
- `xdr_event` e regras de correlação em fase posterior

## Mapeamento de contratos para tabelas
| Fonte | Tabelas principais |
|---|---|
| Flow | `xdr_asset_observation`, `xdr_asset_identifier` |
| DHCP | `xdr_asset_observation`, `xdr_asset_identifier`, `xdr_network_attachment` |
| DNS | `xdr_asset_observation`, `xdr_asset_identifier` |
| SNMP | `xdr_asset_observation`, `xdr_asset_inventory_network`, `xdr_asset_identifier`, `xdr_network_attachment` |
| Wazuh | `xdr_asset_inventory_endpoint`, `xdr_asset_identifier`, `xdr_asset_observation` |
| Sysmon | `xdr_identity_observation`, `xdr_asset_observation`, `xdr_asset_identity_link` |

## Contrato de idempotência
- O coletor deve sempre gerar `source_record_uid`.
- Quando o evento vier sem chave natural, usar hash determinístico sobre campos estáveis da fonte.
- `source_record_uid` precisa ser estável entre retries.
- Duplicidade operacional deve ser contabilizada como `duplicate`, não como `error`.

## Contrato de separação Lab/Prod
- `environment="lab"` para qualquer evento sintético, replay, amostra ou teste.
- APIs operacionais futuras devem filtrar `prod` por default.
- `lab` só entra em telas de diagnóstico ou quando explicitamente solicitado.

## Contrato de matching
- Resolução prioriza contexto do evento: `tenant`, `site`, `segment`, `source_system`.
- Matching deve preferir identificadores fortes: `agent_id`, `serial`, `bios_serial`, `mac`, `glpi_id`.
- `hostname` e `name` sozinhos nunca podem decidir o vínculo se houver colisão.
- Ambiguidade deve persistir `match_status='ambiguous'`.

## Nota de implementação
Os contratos acima já estão codificados em Pydantic, mas ainda não foram ligados a endpoints dedicados de ingestão por fonte. A próxima etapa é materializar os workers/routers que consumirão esses contratos e persistirão nas novas tabelas.
