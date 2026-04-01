# Stack Alvo e Decisao Tecnica XDR 2026-03-17

Data: `2026-03-17`  
Base: assessment consolidado + baseline LAB `20260317_132223`

## 1. Decisao executiva

O `xdr-platform` nao deve continuar tentando ser, ao mesmo tempo:

- CMDB,
- coletor universal,
- broker de streaming,
- SIEM parcial,
- NDR parcial,
- UI executiva,
- e motor de descoberta ativa.

O stack alvo deve separar papeis.

Decisao:

1. `GLPI` permanece como sistema de registro para ITSM e ciclo de vida de ativos.
2. `Active Directory` passa a ser a fonte autoritativa de identidade, grupos e estado de conta.
3. `Wazuh + Sysmon + Windows Security Events` passam a ser a fonte autoritativa de eventos AD/Windows e postura de endpoint.
4. `GLPI Agent` entra como trilha principal de incremento rapido de inventario/discovery no curto prazo.
5. `Netdisco` entra como stack especializada para dispositivos de rede e topologia L2/L3.
6. `Zeek + Suricata + ntopng` entram como stack de rede passiva e deteccao.
7. `Open-AudIT` fica fora do core stack v1; permanece como fallback/benchmark comparativo se `GLPI Agent` nao cumprir os criterios de aceitacao.
8. O `xdr-platform` passa a ser camada de consolidacao canonica, analytics e UX, e nao o ponto onde toda coleta primaria e inventada.

## 2. Stack alvo por dominio

| Dominio | Sistema/ferramenta | Papel | Status decisao |
| --- | --- | --- | --- |
| ITSM / tickets | GLPI | sistema de chamados, fila operacional, workflow | manter |
| CMDB base | GLPI | ativo administrativo, ownership, ciclo de vida | manter |
| AD state | Active Directory + coletor LDAP | usuarios, grupos, OUs, status de conta, ultimo logon, atributos de senha | adicionar |
| Windows / AD events | Wazuh + Sysmon + Windows Event Collection | `4624`, `4625`, `4740`, `4768`, `4769`, `4771`, `4776`, postura de endpoint | adicionar |
| Inventory/discovery incremental | GLPI Agent | network discovery, network inventory, remote inventory | adicionar |
| Network device truth | Netdisco | switches, roteadores, APs, vizinhanca, MAC/IP/porta/VLAN | adicionar |
| Passive network telemetry | Zeek | sessoes e protocolos de rede com alta fidelidade | adicionar |
| Network detection | Suricata | alertas IDS e metadata em `EVE JSON` | adicionar |
| Traffic observability | ntopng | visibilidade de hosts, flows, SNMP e monitoramento de trafego | adicionar |
| Canonical product layer | xdr-platform | consolidacao, enriquecimento, analytics e UX | manter e redesenhar |
| Benchmark/fallback | Open-AudIT | inventario agentless alternativo | manter so em LAB |

## 3. Fonte de verdade por entidade

| Entidade | Fonte primaria | Fonte complementar | Consumidor principal |
| --- | --- | --- | --- |
| Usuario / conta | AD | GLPI requester/contact, Wazuh inventory | xdr-platform |
| Grupo / OU | AD | nenhuma | xdr-platform |
| Ativo administrativo | GLPI | GLPI Agent | xdr-platform |
| Endpoint posture | Wazuh | osquery opcional | xdr-platform |
| Device de rede | Netdisco | GLPI Agent SNMP | xdr-platform |
| Topologia / attachment | Netdisco | DHCP/DNS/flow | xdr-platform |
| Eventos de autenticacao | Wazuh / Windows Security | Sysmon quando aplicavel | xdr-platform |
| Eventos de rede | Zeek / Suricata | ntopng / flow | xdr-platform |
| Chamado / incidente | GLPI | correlacao XDR | xdr-platform |

## 4. Stack de produto interna

### 4.1 Manter

- `PostgreSQL`: store canonico e relacional
- `OpenSearch`: store de eventos brutos e busca temporal
- `FastAPI`: API de produto e jobs de consolidacao
- `React + Vite`: frontend
- `Redis + ARQ`: scheduling e jobs async leves

### 4.2 Simplificar

`Redpanda` e `Data Prepper` nao devem ser tratados como obrigatorios para a fase de estabilizacao do produto.

Decisao:

- fase de estabilizacao: collectors especializados escrevem em `OpenSearch` e/ou `PostgreSQL` por contratos claros;
- fase de escala: `Redpanda` volta apenas se houver fan-out real, replay real e multiplos consumidores independentes.

Regra:

- nao manter complexidade de streaming se o caso real ainda e `0` signal em `prod`.

## 5. Arquitetura alvo

```mermaid
flowchart LR
  subgraph Sources["Primary Sources"]
    AD["Active Directory / LDAP"]
    WAZUH["Wazuh + Sysmon"]
    GLPI["GLPI"]
    GLPIA["GLPI Agent"]
    NETDISCO["Netdisco"]
    ZEEK["Zeek"]
    SURI["Suricata"]
    NTOP["ntopng"]
  end

  subgraph Ingest["Collection / Integration"]
    ADCOL["AD State Collector"]
    GLSYNC["GLPI Sync"]
    ENRICH["Canonical Enrichment Jobs"]
  end

  subgraph Stores["Platform Stores"]
    RAW["OpenSearch Raw / Search"]
    CANON["PostgreSQL Canonical"]
  end

  subgraph Product["xdr-platform"]
    API["FastAPI Product API"]
    UI["React / Vite UI"]
  end

  AD --> ADCOL --> CANON
  WAZUH --> RAW
  GLPI --> GLSYNC --> CANON
  GLPIA --> CANON
  NETDISCO --> CANON
  ZEEK --> RAW
  SURI --> RAW
  NTOP --> RAW
  RAW --> ENRICH --> CANON
  CANON --> API --> UI
  RAW --> API
```

## 6. O que sai do core stack

Itens que nao entram como pilar da arquitetura v1:

- `Open-AudIT` como core de producao
- scan engine placeholder do `xdr-platform`
- narrativa de multi-coletor proprietario improvisado dentro do backend atual
- environment toggle de produto
- correlacao duplicada entre `xdr_correlation` e `xdr_asset_identity_link`

## 7. Decisoes por tecnologia

### 7.1 GLPI Agent vs Open-AudIT

Decisao:

- `GLPI Agent` entra no target core stack.
- `Open-AudIT` fica como benchmark de pressao.

Razao:

- menor atrito com o ecossistema atual;
- melhor aderencia ao CMDB existente;
- menor custo politico e operacional para adocao;
- suficiente para a primeira rodada de incremento de inventario/discovery.

Gate de permanencia:

- se o `GLPI Agent` nao melhorar cobertura/materialidade de inventario em janela de validacao controlada, `Open-AudIT` volta para decisao de substituicao.

### 7.2 Wazuh

Decisao:

- `Wazuh` e obrigatorio no target para fechar a lacuna AD/security/endpoint.

Razao:

- entrega eventos de Windows e inventario de endpoint de forma operacional;
- encaixa melhor no problema real do que continuar inventando schemas AD sem fonte;
- permite construir timeline por usuario e por host com last-mile pratico.

### 7.3 Netdisco

Decisao:

- `Netdisco` entra como fonte especializada de infraestrutura de rede.

Razao:

- resolve problema que nem GLPI nem Wazuh enderecam bem:
  - MAC tables
  - switch ports
  - VLANs
  - relacionamento L2/L3

### 7.4 Zeek + Suricata + ntopng

Decisao:

- manter a trilha passiva de rede, mas externalizar sua responsabilidade para ferramentas proprias e maduras.

Razao:

- o repositorio atual modela `zeek` e `suricata`, mas nao prova operacao real;
- a stack deve receber eventos dessas ferramentas, nao simular suporte.

## 8. Contratos de ingestao obrigatorios

### 8.1 AD state

Obrigatorio persistir:

- `identity_source = ad`
- `samaccountname`
- `userPrincipalName`
- `displayName`
- `mail`
- `dn`
- `memberOf`
- `enabled`
- `whenChanged`
- `lastLogonTimestamp`
- `badPwdCount`
- `lockoutTime`
- `pwdLastSet`
- `userAccountControl`

### 8.2 Windows / AD events

Obrigatorio persistir:

- `event_id`
- `computer`
- `domain`
- `target_user`
- `subject_user`
- `logon_type`
- `source_ip`
- `status/substatus`
- `event_time`
- `agent_id`
- `channel`

### 8.3 Network devices

Obrigatorio persistir:

- `sysName`
- `sysDescr`
- `sysObjectID`
- `serial`
- `vendor`
- `model`
- `mgmt_ip`
- `mac`
- `switch_port`
- `vlan`
- `neighbor`

### 8.4 Traffic telemetry

Obrigatorio persistir:

- `src_ip`
- `dst_ip`
- `src_port`
- `dst_port`
- `proto`
- `sensor_id`
- `site`
- `segment`
- `event_time`
- `flow_id/session_uid` quando houver

## 9. Criterios de aceitacao do stack alvo

O stack so e aceito se provar:

1. `AD`: pelo menos `90%` das identidades ativas com `dn`, `mail`, `enabled`, `lastLogonTimestamp`.
2. `Windows events`: top `4625` por usuario e `4740` por conta disponiveis com latencia operacional.
3. `Inventory`: reducao material do bucket `unknown` e enriquecimento de fabricante/modelo/serial/IP.
4. `Network`: devices de infraestrutura e MAC/VLAN/porta disponiveis em fonte autoritativa.
5. `Traffic`: cobertura por subnet/site e freshness de sensores sem depender de mock/manual assets.

## 10. Anti-padroes proibidos

- criar campo canonico sem fonte primaria definida;
- criar card executivo sem formula e proveniencia;
- usar `lab` para inflar cobertura de `prod`;
- manter duas tabelas canonicas para o mesmo relacionamento em producao;
- tratar placeholder como feature de produto;
- manter segredos reais versionados.

## 11. Resultado final esperado

No desenho alvo:

- `GLPI` governa ticket e ciclo de vida;
- `AD` governa identidade;
- `Wazuh` governa eventos e endpoint posture;
- `Netdisco` governa rede L2/L3;
- `Zeek/Suricata/ntopng` governam rede passiva;
- `xdr-platform` consolida, explica e apresenta.

Essa e a definicao oficial de stack a partir deste assessment.
