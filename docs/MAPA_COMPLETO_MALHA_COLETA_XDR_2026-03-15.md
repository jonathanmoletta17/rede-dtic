# Mapa Completo da Malha de Coleta — XDR Platform

Data: 2026-03-15

## Objetivo
Descrever, com o maior nivel de detalhe pratico possivel, como montar uma malha de coleta capaz de mapear:
- tudo o que trafega na rede;
- tudo o que aparece e desaparece da rede;
- tudo o que se conecta a infraestrutura;
- tudo o que puder ser relacionado a um ativo e a uma identidade.

Este mapa assume a decisao ja consolidada:
- GLPI nao e mais fonte primaria de descoberta;
- GLPI passa a ser enrichment;
- a descoberta primaria vem de rede, endpoint e fontes de controle.

## 1. Visao Geral

### O que queremos formar
Uma base unica de observacoes sobre ativos e identidades, na qual cada item da rede possa ser descrito por:
- presenca;
- localizacao de rede;
- identidade tecnica;
- identidade humana observada;
- inventario;
- historico;
- sinais de seguranca;
- sinais operacionais.

### Como isso deve ser construído
Em camadas:
1. Coleta passiva de rede
2. Coleta ativa dirigida
3. Coleta de endpoint
4. Coleta de control-plane
5. Enrichment administrativo
6. Camada canônica de consolidacao

## 2. Classes de Ativo Que Precisamos Cobrir

### Classe A — Workstations e notebooks
Exemplos:
- Windows desktops
- notebooks corporativos
- terminais

Principais fontes:
- DHCP
- DNS
- Flow/IPFIX
- Zeek
- Suricata
- Wazuh Agent
- Sysmon
- WMI/WinRM/Impacket
- GLPI
- AD/LDAP

### Classe B — Servidores
Exemplos:
- Windows Server
- Linux servers
- VMs

Principais fontes:
- Flow/IPFIX
- Zeek
- Suricata
- Wazuh
- Syslog/journald
- SSH interrogation
- SNMP em alguns casos
- hypervisor/vCenter
- GLPI

### Classe C — Network devices
Exemplos:
- switches
- roteadores
- firewalls
- access points
- controladores

Principais fontes:
- SNMP
- APIs dos fabricantes
- syslog
- Flow/IPFIX exporters
- LLDP/CDP
- CAM table
- ARP/ND table
- GLPI

### Classe D — Printers e MFD
Principais fontes:
- DHCP
- DNS
- SNMP
- HTTP banner
- Flow/IPFIX
- GLPI

### Classe E — IoT, cameras, appliances, thin devices
Principais fontes:
- DHCP
- DNS
- Flow/IPFIX
- Zeek
- HTTP/TLS banner
- SNMP quando houver
- Wi-Fi controller

### Classe F — Mobile e BYOD
Principais fontes:
- DHCP
- Wi-Fi controller
- NAC/802.1X
- VPN
- DNS
- Flow/IPFIX

Limite:
- sem MDM/NAC/Wi-Fi controller, essa classe fica subobservada.

## 3. Mapa Completo de Fontes de Coleta

## 3.1 Flow/IPFIX

### O que ve
- origem/destino IP
- porta origem/destino
- protocolo
- bytes/pacotes
- janela temporal
- exporter/sensor

### O que entrega de valor
- ativos que realmente trafegam;
- baseline de comunicacao;
- cobertura horizontal da rede;
- indicador de presenca recente;
- suporte para beaconing e IOC.

### O que nao resolve sozinho
- MAC
- serial
- usuario humano
- ownership
- ativos silenciosos

### Uso no XDR
- criar `network_observation`
- alimentar `last_network_seen`
- base para `online_status`
- base para cobertura `assets_with_signal_24h`

## 3.2 Zeek

### O que ve
- sessoes de conexao
- metadata de protocolo
- DNS
- HTTP
- TLS
- SMB
- Kerberos
- NTLM

### O que entrega de valor
- profundidade sem payload bruto por padrao;
- riqueza de contexto para `identity <-> asset`;
- pistas fortes de hostname, dominio, servico e comportamento.

### O que nao resolve sozinho
- inventario de hardware;
- serial;
- ownership administrativo.

### Uso no XDR
- `observed_session`
- `xdr_event`
- enrichment de fluxo
- trilha de evidencias do SOC

## 3.3 Suricata

### O que ve
- alertas IDS
- fluxos
- DNS
- HTTP
- TLS
- arquivos/eventos conforme configuracao

### O que entrega de valor
- deteccao;
- IOC;
- assinatura;
- evento operacional de seguranca.

### O que nao resolve sozinho
- nao substitui inventario;
- nao deve ser usado como fonte primaria de identidade do asset.

### Uso no XDR
- `xdr_event`
- `xdr_alert`
- evidencias de SOC
- `source_heartbeat`

## 3.4 DHCP

### O que ve
- MAC
- IP concedido
- hostname pedido
- vendor class
- client identifier
- horario de concessao/renovacao

### O que entrega de valor
- melhor elo entre MAC, hostname e IP;
- presenca de dispositivo mesmo antes de trafego rico;
- muito util para ativos nao gerenciados;
- excelente para classes `IoT`, `printer`, `mobile`.

### O que nao resolve sozinho
- nao ve software/processo;
- pode ter hostname ruim ou vazio;
- depende de acesso aos leases/logs.

### Uso no XDR
- `asset_identifier` do tipo `mac`, `ip`, `hostname`, `dhcp_client_id`
- `control_plane_observation`
- `network_presence`

## 3.5 DNS

### O que ve
- queries/resolutions
- FQDNs consultados
- IPs associados
- nome reverso

### O que entrega de valor
- FQDN canônico;
- reputacao por destino;
- amarração `hostname <-> IP`;
- descoberta indireta de ativos e servicos.

### Uso no XDR
- enrichment de ativo
- enrichment de sessao
- apoio ao matching

## 3.6 ARP / ND

### O que ve
- `IP <-> MAC`
- presenca local de L2/L3

### O que entrega de valor
- vinculo tecnico forte entre IP e MAC;
- presenca imediata na rede local;
- correcao de conflitos de IP.

### Limite
- vale mais para segmentos observados ou tabelas do core;
- nao substitui flow/DHCP.

## 3.7 CAM Table / MAC Table / LLDP / CDP

### O que ve
- MAC observado em switch/porta
- vizinhanca de dispositivos
- uplinks e edges
- topologia local

### O que entrega de valor
- localizacao fisica/logica do dispositivo;
- `asset <-> switch <-> porta <-> VLAN`;
- resolucao operacional muito forte para troubleshooting.

### Uso no XDR
- `asset_relationship`
- `network_attachment`
- mapa de presenca por segmento

## 3.8 Wi-Fi Controller / NAC / VPN

### O que ve
- associacoes Wi-Fi
- usuario autenticado
- SSID
- AP/controlador
- VPN sessions
- postura/NAC

### O que entrega de valor
- identidade humana observada;
- classe de dispositivo;
- localizacao logica;
- ativos moveis e BYOD.

### Uso no XDR
- `identity_observation`
- `observed_session`
- `asset_presence`

## 3.9 Wazuh Agent

### O que ve
- inventario de endpoint
- software/pacotes
- hardware
- eventos de sistema
- file integrity
- logs do host

### O que entrega de valor
- heartbeat operacional;
- profundidade de endpoint;
- fonte de verdade forte para host gerenciado.

### Uso no XDR
- `endpoint_observation`
- `asset_endpoint_inventory`
- `last_endpoint_seen`
- `online_status`

## 3.10 Sysmon

### O que ve
- process creation
- network connections
- image loads
- file creation
- event IDs de seguranca

### O que entrega de valor
- correlação identidade-processo-conexao;
- timeline rica de host Windows;
- evidencias de SOC.

### Uso no XDR
- `xdr_event`
- `identity_observation`
- `observed_session`
- enriquecimento de alerta

## 3.11 WMI / WinRM / RPC interrogation

### O que ve
- BIOS serial
- usuario logado
- software
- monitores
- fabricante/modelo
- hardware do host

### O que entrega de valor
- enrichment profundo em Windows;
- muito bom para consolidacao canônica de ativos Windows.

### Limite
- requer credencial;
- nao serve como discovery universal continuo;
- melhor como enrich seletivo.

### Uso no XDR
- job ativo de enrichment;
- confianca alta para `serial`, `bios_serial`, `last_user`, `monitors`.

## 3.12 SNMP

### O que ve
- `sysName`
- `sysDescr`
- `sysLocation`
- interfaces
- status de porta
- tabelas de MAC
- contadores
- impressoras e equipamentos de rede

### O que entrega de valor
- discovery e enrichment fortes para rede/printers;
- fonte primaria para `network_device`.

### Limite
- comunidade/credencial;
- variacao por fabricante;
- nem todo host endpoint expõe SNMP.

### Uso no XDR
- `asset_class=network_device|printer`
- `network_attachment`
- `asset_network_profile`

## 3.13 Nmap / active probing

### O que ve
- host up
- portas abertas
- fingerprint OS
- servicos aparentes

### O que entrega de valor
- acha hosts silenciosos em relacao a flow recente;
- cria seeds para WMI/SNMP/SSH;
- mede superficie exposta.

### Limite
- scan ativo tem custo e risco;
- nao deve ser usado como unica base continua.

### Uso no XDR
- `scan_result`
- `asset_observation`
- orquestracao de enrichment

## 3.14 GLPI

### O que ve
- inventario administrativo
- software
- ownership
- localizacao
- tickets
- componentes
- historico operacional

### O que entrega de valor
- enrichment fortissimo;
- contexto de negocio;
- ownership;
- dados historicos;
- reconciliation com CMDB.

### O que nao deve mais fazer sozinho
- discovery primario

### Uso no XDR
- `asset_inventory_glpi`
- `asset_ticket_profile`
- `ownership_profile`

## 3.15 AD / LDAP

### O que ve
- usuarios
- computadores do dominio
- grupos
- OUs
- status de conta
- `lastLogonTimestamp`
- atributos de conta

### O que entrega de valor
- identidade canônica;
- contexto de dominio;
- contas tecnicas;
- maquinas conhecidas pelo AD.

### Uso no XDR
- `identity_canonical`
- `asset_identity_hints`
- risco de identidade

## 4. Matriz de Atributos Coletáveis por Fonte

| Atributo | Flow | Zeek | Suricata | DHCP | DNS | ARP/CAM | Wazuh | Sysmon | WMI | SNMP | Nmap | GLPI | AD |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| IP | sim | sim | sim | sim | sim | sim | sim | nao principal | sim | sim | sim | sim | parcial |
| MAC | nao | raro | raro | sim | nao | sim | interfaces | nao | sim | sim | nao | parcial | nao |
| Hostname | parcial | parcial | parcial | sim | sim | nao | sim | sim | sim | sim | parcial | sim |
| FQDN | nao | sim | parcial | nao | sim | nao | parcial | parcial | parcial | nao | parcial | parcial | sim |
| Usuario observado | nao | parcial | raro | nao | nao | nao | sim | sim | sim | nao | nao | atribuicao | sim |
| Serial/BIOS | nao | nao | nao | nao | nao | nao | parcial | nao | sim | raro | nao | sim | nao |
| Fabricante/Modelo | nao | nao | nao | vendor class parcial | nao | nao | sim | nao | sim | sim | parcial | sim | nao |
| Software | nao | nao | nao | nao | nao | nao | sim | parcial | sim | nao | nao | sim | nao |
| Interfaces/port status | nao | nao | nao | nao | nao | sim | sim | nao | parcial | sim | nao | parcial | nao |
| Ticket/ownership | nao | nao | nao | nao | nao | nao | nao | nao | nao | nao | nao | sim | parcial |

## 5. Mapa Completo de Pessoas e Identidades

### Fontes para "quem"
Precisamos tratar a identidade humana como entidade própria, nao um campo incidental.

Fontes:
- AD / LDAP
- Sysmon / Security logs
- Wazuh
- VPN
- NAC / 802.1X
- Wi-Fi controller
- GLPI ownership
- WMI `last_user`

### Atributos principais de identidade
- username
- UPN
- DN
- SID
- display_name
- email
- tenant/context
- grupos
- risk_score
- ultimos ativos observados
- ultimo logon observado
- origem da observacao

### Tipos de relacao `identity <-> asset`
- owner_administrativo
- usuario_logado
- usuario_observado_em_rede
- usuario_vpn
- usuario_wifi
- conta_de_servico
- tecnico_responsavel

### Regras
- ownership GLPI nunca deve sobrescrever usuario observado;
- usuario observado nunca deve apagar ownership;
- o ativo pode ter multiplas relacoes simultaneas, com tipo, fonte e janela temporal.

## 6. Modelo Canônico Recomendado

## 6.1 Entidades principais

### `xdr_asset_canonical`
Representa o ativo consolidado.

Campos recomendados:
- `id`
- `asset_class`
- `canonical_name`
- `primary_ip`
- `primary_mac`
- `manufacturer`
- `model`
- `serial`
- `bios_serial`
- `site`
- `segment`
- `status`
- `first_seen`
- `last_seen`
- `last_network_seen`
- `last_endpoint_seen`
- `last_controlplane_seen`
- `confidence_score`

### `xdr_asset_identifier`
Representa um identificador associado ao ativo.

Campos:
- `id`
- `asset_id`
- `identifier_type`
- `identifier_value_normalized`
- `source_system`
- `confidence`
- `is_primary`
- `first_seen`
- `last_seen`

Tipos esperados:
- `ip`
- `mac`
- `hostname`
- `fqdn`
- `serial`
- `bios_serial`
- `glpi_id`
- `agent_id`
- `sysname`
- `dhcp_client_id`

### `xdr_asset_observation`
Representa a observacao bruta de um ativo por uma fonte.

Campos:
- `id`
- `asset_id` nullable durante pre-merge
- `source_type`
- `source_system`
- `environment`
- `tenant`
- `site`
- `segment`
- `observed_at`
- `src_ip`
- `dst_ip`
- `src_port`
- `dst_port`
- `protocol`
- `sensor_id`
- `collector_id`
- `raw_ref`
- `match_status`
- `match_reason`

### `xdr_identity_canonical`
Representa a identidade consolidada.

Campos:
- `id`
- `canonical_username`
- `display_name`
- `email`
- `dn`
- `sid`
- `is_active`
- `risk_score`
- `first_seen`
- `last_seen`

### `xdr_identity_observation`
Observacao de identidade em evento/logon/conexao.

Campos:
- `id`
- `identity_id`
- `source_type`
- `source_system`
- `observed_username`
- `observed_domain`
- `asset_id`
- `observed_at`
- `raw_ref`

### `xdr_asset_identity_link`
Relaciona ativo e identidade com tipagem.

Campos:
- `id`
- `asset_id`
- `identity_id`
- `link_type`
- `source_system`
- `confidence`
- `first_seen`
- `last_seen`
- `is_active`

Tipos:
- `owner_glpi`
- `user_logged_on`
- `user_observed`
- `user_vpn`
- `user_wifi`
- `service_account`

### `xdr_network_attachment`
Relaciona ativo a ponto de rede.

Campos:
- `id`
- `asset_id`
- `switch_asset_id`
- `port_name`
- `vlan`
- `ssid`
- `ap_name`
- `source_system`
- `first_seen`
- `last_seen`

## 6.2 Enrichments

### `xdr_asset_inventory_glpi`
- `asset_id`
- `tenant`
- `glpi_id`
- `entity_id`
- `location_id`
- `assigned_user`
- `contact`
- `os_name`
- `manufacturer`
- `model`
- `software_summary`
- `monitor_summary`
- `ticket_summary`
- `last_glpi_sync`

### `xdr_asset_inventory_endpoint`
- `asset_id`
- `agent_id`
- `os_name`
- `os_version`
- `cpu`
- `ram_gb`
- `storage_total`
- `storage_free`
- `antivirus_name`
- `antivirus_status`
- `software_inventory_ref`
- `last_inventory_at`

### `xdr_asset_inventory_network`
- `asset_id`
- `sysname`
- `sysdescr`
- `syslocation`
- `interface_count`
- `port_counters`
- `last_snmp_poll_at`

## 7. Regras de Merge

### Prioridade por identificador
1. serial / bios_serial
2. agent_id
3. glpi_id dentro do contexto certo
4. MAC
5. hostname + subnet + janela temporal
6. IP isolado apenas como heuristica temporaria

### Regras críticas
- hostname sozinho nunca pode colar asset se houver ambiguidade;
- IP sozinho nao pode consolidar definitivamente ativo historico;
- MAC deve ter janela temporal e contexto de rede;
- serial e BIOS serial tem prioridade alta;
- `lab` nunca pode mergear silenciosamente com `prod`.

### Buckets de conflito obrigatorios
- `ambiguous_hostname`
- `ambiguous_ip`
- `mac_conflict`
- `serial_conflict`
- `multi_source_identity_conflict`

Quando houver conflito:
- observacao entra;
- ativo nao e unido automaticamente;
- fica em fila de reconciliacao.

## 8. Como Reaproveitar o Que Ja Existe

## 8.1 No `xdr-platform`
Manter e reaproveitar:
- OpenSearch
- Data Prepper
- `xdr_event`
- `xdr_observed_session`
- telemetria/status/pipeline endpoints
- canonical identity service
- correlation framework

Refatorar:
- `xdr_asset` deixa de ser exclusivamente `glpi_computers`
- matching telemetrico precisa sair do `hostname first`
- `xdr_monitor` precisa chave de origem e estado atual

## 8.2 No `asset-hunter`
Reaproveitar conceitualmente:
- `scanner_core.py` para discovery ativa local
- `snmp_scan.py` para enrichment SNMP
- `wmi_scan.py` para enrichment Windows
- `fingerprinting.py` para fallback de classificacao
- `monitor.py` como base de monitoracao ativa

Limites do `asset-hunter` atual:
- baseado em SQLite e logica local;
- ainda nao encaixa no modelo multifuente canônico do XDR;
- forte em ativa e enrichment, fraco em observacao passiva e correlacao temporal.

Conclusao:
- `asset-hunter` deve virar biblioteca/worker de discovery ativa e enrichment, nao produto paralelo.

## 9. Cobertura Esperada por Classe

### Workstations gerenciadas
Com:
- DHCP + DNS + Flow + Wazuh + Sysmon + WMI + GLPI

Cobertura esperada:
- muito alta

Campos esperados:
- IP, MAC, hostname, serial, software, usuario, heartbeat, ownership, monitor, eventos

### Workstations nao gerenciadas
Com:
- DHCP + DNS + Flow + Zeek + Nmap

Cobertura esperada:
- media

Campos esperados:
- IP, MAC, hostname parcial, servicos, presenca, segmento

### Printers
Com:
- DHCP + DNS + SNMP + HTTP banner + GLPI

Cobertura esperada:
- alta

Campos esperados:
- IP, MAC, hostname, sysDescr, fabricante, modelo, contadores, localizacao parcial

### Switches/firewalls/APs
Com:
- SNMP + syslog + Flow exporter + APIs + GLPI

Cobertura esperada:
- alta, se houver credenciais e acesso

### Mobile/BYOD
Com:
- Wi-Fi controller + NAC + DHCP + DNS + VPN + Flow

Cobertura esperada:
- boa no perimetro de acesso, menor em profundidade de endpoint

## 10. Roadmap Técnico

### Fase 0 — Fundacao de dados
1. Criar entidades de observacao e identificadores.
2. Criar separacao `prod/lab`.
3. Introduzir regras de merge e fila de conflito.

### Fase 1 — Presenca em rede
4. Ingestao de Flow/IPFIX real.
5. DHCP leases.
6. DNS logs/resolution feed.
7. ARP/CAM tables do core.

### Fase 2 — Profundidade de rede
8. Zeek em segmentos criticos.
9. Suricata em segmentos criticos.
10. Wi-Fi/VPN/NAC/control-plane.

### Fase 3 — Profundidade de endpoint
11. Wazuh Agent.
12. Sysmon.
13. WMI/SNMP enrichment dirigido.

### Fase 4 — Enrichment administrativo
14. GLPI como enrichment.
15. AD/LDAP como identidade canônica.
16. Tickets e ownership.

## 11. Definições Operacionais

### O que e "ativo observado"
Ativo que possui pelo menos uma observacao valida em qualquer fonte no periodo definido.

### O que e "ativo enriquecido"
Ativo observado que possui pelo menos uma camada adicional de detalhe administrativo ou de endpoint.

### O que e "ativo canônico confiável"
Ativo observado cujo merge atingiu score suficiente e nao caiu em bucket de conflito.

### O que e "cobertura da rede"
`ativos_observados_24h / ativos_estimados_do_universo`

Observacao:
- isso nao e igual a `correlated_assets / total_assets_glpi`

## 12. Resultado Esperado
Quando essa malha estiver pronta, o XDR deixa de responder:
- "quantos computadores o GLPI conhece?"

E passa a responder:
- quais ativos estao falando agora;
- quais ativos apareceram nas ultimas 24h;
- quais nao tem agente;
- quais nao tem owner;
- quais mudaram de IP/MAC/porta;
- quais usuarios apareceram em quais ativos;
- quais ativos sao desconhecidos do GLPI;
- quais ativos sao conhecidos, mas nunca mais foram vistos;
- quais ativos de rede sustentam quais ativos finais.

## Conclusão
O mapa completo da rede nao nasce de uma tabela unica de ativos. Ele nasce de uma malha de observações.

O desenho correto para o XDR e:
- coletar primeiro o maximo de sinais tecnicos;
- consolidar depois em ativo canônico;
- enriquecer depois com GLPI, AD, tickets e ownership;
- operar em cima de score, tempo e contexto, e nao em cima de cadastro estático.
