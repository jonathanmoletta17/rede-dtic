# Fases de Implementação por Fonte v1

Data: 2026-03-15  
Objetivo: sair do desenho para uma implantação controlada da malha de descoberta primária, priorizando cobertura operacional e consistência de matching.

## Sequenciamento fechado

### Fase 0: Fundação técnica
Pré-condições:
- migration [a81c58a1f9db_canonical_observation_foundation.py](/home/workbench/code/apps/xdr-platform/backend/alembic/versions/a81c58a1f9db_canonical_observation_foundation.py) aplicada
- contratos Pydantic disponíveis em [observation.py](/home/workbench/code/apps/xdr-platform/backend/app/schemas/observation.py)
- OpenSearch/Data Prepper operacionais
- separação `lab/prod` definida na ingestão

Entregas:
- tabelas novas criadas
- `source_record_uid` obrigatório em produção
- métrica de `created`, `duplicate`, `error`, `ambiguous_match` por fonte

Gate:
- banco atualizado sem regressão nas APIs atuais

## Fase 1: DHCP, DNS e Flow
Justificativa:
- estas três fontes entregam a maior expansão inicial de cobertura sem depender de agente instalado em endpoint
- são as fontes mais importantes para encontrar ativos fora do GLPI

### 1. DHCP
Objetivo:
- transformar concessão de lease em descoberta operacional de ativo

Implementação:
- criar coletor/normalizador de logs ou feed DHCP
- mapear para `DhcpLeaseObservationIn`
- persistir em `xdr_asset_observation`
- projetar identificadores em `xdr_asset_identifier`

Critérios:
- lease novo cria ou atualiza identificadores de IP/MAC
- ativo sem GLPI passa a existir operacionalmente

### 2. DNS
Objetivo:
- enriquecer resolução hostname/FQDN e atividade de cliente

Implementação:
- coletar query logs recursivos ou authoritative conforme disponibilidade
- mapear para `DnsObservationIn`
- persistir consultas/respostas úteis à correlação

Critérios:
- hostname/FQDN observados entram no conjunto de identificadores do ativo
- conflitos de hostname ficam explicitados

### 3. Flow/IPFIX
Objetivo:
- medir presença, comunicação e cobertura de tráfego

Implementação:
- habilitar exportação no core e segmentos críticos
- normalizar para `FlowObservationIn`
- persistir observação e atualizar cobertura operacional

Status de código atual:
- rotas de ingestão `flow/dhcp/dns` já materializadas
- coletor agendado `run_observation_ingest` já implementado para consumir `xdr-flow-*`, `xdr-dhcp-*`, `xdr-dns-*`
- matching canônico já impede vínculo incorreto por first-match em hostname

Critérios:
- `online_status` pode passar a ser sustentado por flow real
- `coverage_24h` cresce com base em sinais efetivos

Gate Fase 1:
- ativos com sinal de `DHCP/DNS/Flow` em 24h >= 40%
- duplicidade operacional < 2%
- match ambíguo contabilizado e visível

## Fase 2: SNMP, Wazuh e Sysmon
Justificativa:
- adiciona profundidade de inventário e identidade
- fecha lacunas que flow/DHCP/DNS não resolvem sozinhos

### 4. SNMP
Objetivo:
- descobrir equipamentos de rede, impressoras, APs e dispositivos gerenciáveis

Implementação:
- sondagem dirigida por ranges conhecidos
- mapear para `SnmpObservationIn`
- persistir em observação, inventory network e attachment

Critérios:
- switches, impressoras e network equipment entram no mapa canônico
- anexos `switch_port` e `vlan` passam a existir onde possível

### 5. Wazuh
Objetivo:
- trazer heartbeat e inventário confiável do endpoint

Implementação:
- rollout por ondas
- coletar inventário de hardware/software e heartbeat
- mapear para `WazuhInventoryObservationIn`

Critérios:
- `xdr_asset_inventory_endpoint` começa a ser a principal verdade de inventário de estação gerenciada
- `last_heartbeat_at` sustenta online operacional de endpoints cobertos

### 6. Sysmon
Objetivo:
- introduzir identidade observada e evento de alto valor correlacionável

Implementação:
- coletar eventos via WEF/Wazuh pipeline
- mapear para `SysmonObservationIn`
- persistir identidade observada e vínculo asset-identidade

Critérios:
- `xdr_asset_identity_link` começa a refletir uso real
- regras de brute force, logon e processo podem sair do placeholder

Gate Fase 2:
- cobertura de ativo com algum sinal em 24h >= 80%
- endpoints prioritários com heartbeat válido >= 70%
- vínculo asset-identidade por evidência já operacional

## Ordem técnica recomendada
1. Persistência básica em observação.
2. Projeção de identificadores.
3. Matching determinístico com bucket de ambiguidade.
4. Enrichment especializado por fonte.
5. KPIs e telas operacionais usando a nova base.

## Dependências por fonte
| Fonte | Dependência principal | Risco principal |
|---|---|---|
| DHCP | acesso a logs/feed DHCP | ausência de hostname confiável |
| DNS | acesso a query logs | alto volume e ruído |
| Flow | exportação no core/firewall | colisão de hostname e NAT |
| SNMP | credenciais e ranges válidos | baixa padronização de OIDs |
| Wazuh | rollout de agente | cobertura parcial por onda |
| Sysmon | política/WEF/Wazuh | volume alto e tuning de ruído |

## O que fica fora desta entrega
- redesign visual amplo
- automação completa de backfill histórico
- reconciliação final de KPIs no dashboard
- migração física de `xdr_asset` para nova entidade canônica

## Próximos artefatos de código recomendados
1. Serviço de ingestão por contrato com upsert idempotente.
2. Worker por fonte: `dhcp_ingest_tick`, `dns_ingest_tick`, `flow_ingest_tick`, `snmp_ingest_tick`, `wazuh_ingest_tick`, `sysmon_ingest_tick`.
3. Serviço de matching canônico asset/identity usando `xdr_asset_identifier`.
4. Endpoint operacional de cobertura `GET /api/v1/telemetry/coverage`.
