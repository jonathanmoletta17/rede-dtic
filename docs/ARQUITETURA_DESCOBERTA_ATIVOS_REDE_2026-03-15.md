# Arquitetura de Descoberta de Ativos de Rede — XDR Platform

Data: 2026-03-15

## Tese Central
O GLPI nao deve continuar como fonte primaria de descoberta de ativos.

Ele deve passar a ser:
- fonte de enriquecimento;
- fonte de ownership/processo;
- fonte de historico operacional de CMDB;
- uma das evidencias do ativo, nao a verdade inicial sobre a existencia dele na rede.

A descoberta primaria precisa vir de uma arquitetura propria de observacao e interrogacao da rede.

## Objetivo Realista
Queremos "coletar tudo que trafega na rede". Tecnicamente, isso exige separar tres universos:

1. Ativos que estao falando agora.
2. Ativos que existem na rede, mas estao silenciosos no momento.
3. Ativos conhecidos apenas por sistemas de controle/inventario.

Nenhuma tecnologia sozinha cobre os tres universos.

Por isso a arquitetura correta e multicamada:
- descoberta passiva;
- descoberta ativa;
- fontes de controle;
- agentes/telemetria de endpoint;
- camada canônica de identidade do ativo.

## Diagnostico do Estado Atual

### O que o XDR faz hoje
- descobre ativos basicamente via `glpi_computers`;
- enriquece com interfaces, softwares, tickets e monitores do GLPI;
- calcula `online` por telemetria recente;
- tem infraestrutura OpenSearch/Data Prepper pronta;
- ainda nao possui cobertura de telemetria operacional distribuida.

### O que isso limita
- se o GLPI esta desatualizado, o XDR nasce atrasado;
- ativos fora do GLPI simplesmente nao entram;
- equipamentos de rede, impressoras e outros dispositivos podem ficar invisiveis;
- hostnames duplicados e ownership inconsistente contaminam correlacao e SOC.

## Princípio de Projeto

### Nova fonte de verdade
A verdade primaria da existencia do ativo passa a ser:
- "foi observado em rede/endpoint/control-plane"

E nao:
- "esta cadastrado no GLPI"

### Nova hierarquia de confianca
1. Observacao direta de rede e endpoint
2. Fontes de controle da infraestrutura
3. Inventario/CMDB
4. Ajustes manuais

## Modelo Alvo de Descoberta

### Camada 1 — Descoberta passiva de rede
Serve para descobrir o que efetivamente aparece ou trafega na rede, mesmo sem agente.

#### 1.1 Flow do core e borda
Tecnologia recomendada:
- NetFlow/IPFIX exportado por core switches, firewalls e roteadores

Por que:
- cobertura horizontal ampla;
- baixo custo relativo;
- bom para saber `quem falou com quem`, `quando`, `quantas vezes`, `volume`.

Limite:
- nao entrega contexto profundo de aplicacao sozinho;
- host silencioso nao aparece.

Referencias:
- [RFC 7011 IPFIX](https://www.rfc-editor.org/rfc/rfc7011)
- [RFC 3954 NetFlow v9](https://www.rfc-editor.org/rfc/rfc3954)

#### 1.2 Sensores Zeek
Tecnologia recomendada:
- Zeek em SPAN/TAP de segmentos criticos

Por que:
- `conn.log` fornece a fundacao da sessao de rede;
- logs adicionais permitem ver SMB, Kerberos, NTLM, HTTP, DNS, TLS e outros protocolos;
- excelente para construir sessao observada e contexto de identidade.

Valor operacional:
- sessao;
- servico observado;
- origem/destino;
- direcao;
- comportamento;
- enriquecimento para correlacao.

Referencias:
- [Zeek conn.log](https://docs.zeek.org/en/v6.1.1/logs/conn.html)
- [Zeek SMB logs](https://docs.zeek.org/en/current/logs/smb.html)
- [Zeek quickstart](https://docs.zeek.org/en/v4.2.2/quickstart.html)

#### 1.3 Sensores Suricata
Tecnologia recomendada:
- Suricata com EVE JSON nos mesmos pontos criticos do Zeek

Por que:
- agrega IDS/IOC/assinaturas;
- gera `alert`, `dns`, `http`, `tls`, `arp`, `netflow`, `stats` em JSON;
- adiciona valor de deteccao e nao so observacao.

Valor operacional:
- IOC communication;
- classificacao de trafego suspeito;
- telemetria de seguranca por sessao;
- evidencias para SOC.

Referencias:
- [Suricata EVE](https://docs.suricata.io/en/latest/output/eve/index.html)
- [Suricata output](https://docs.suricata.io/en/suricata-8.0.2/output/)
- [Suricata EVE format](https://docs.suricata.io/en/latest/output/eve/eve-json-format.html)

#### 1.4 DHCP / ARP / ND / CAM / LLDP
Isso nao deve ficar fora da arquitetura.

Essas fontes sao criticas para transformar "trafego" em "ativo".

Fontes recomendadas:
- leases DHCP;
- tabelas ARP/ND do core;
- CAM tables/MAC tables de switches;
- LLDP/CDP quando disponiveis;
- logs/controladores Wi-Fi;
- VPN concentrators;
- NAC/802.1X se existir.

Por que:
- entregam presenca e adjacencia de rede;
- ajudam a ligar `IP <-> MAC <-> switch/porta <-> segmento`;
- fecham o gap que flow sozinho nao resolve.

Observacao:
- parte dessa coleta pode vir por SNMP, API de controlador, syslog ou exportacao de arquivos.

### Camada 2 — Descoberta ativa
Serve para achar ativos silenciosos ou enriquecer ativos vistos passivamente.

#### 2.1 Host discovery
Tecnologia recomendada:
- Nmap para discovery dirigido por range/subnet

Uso correto:
- `-sn` para descoberta leve;
- combinacao de sondas TCP/ICMP/ARP conforme segmento;
- janelas controladas;
- ranges explicitamente autorizados.

O que a documentacao oficial deixa claro:
- o Nmap usa diferentes probes de descoberta;
- em redes locais ethernet, ARP/ND e usado por padrao porque e mais eficiente;
- scans intensos `-Pn` em tudo sao possiveis, mas custosos e intrusivos.

Referencias:
- [Nmap host discovery](https://nmap.org/book/man-host-discovery.html)
- [Nmap host discovery controls](https://nmap.org/book/host-discovery-controls.html)
- [Nmap OS detection](https://nmap.org/book/man-os-detection.html)

#### 2.2 Interrogacao seletiva
Depois da descoberta, aplicar enriquecimento por tipo de ativo.

Windows:
- WMI/WinRM/RPC conforme capacidade operacional

Linux:
- SSH seletivo onde houver autorizacao

Equipamentos de rede e impressoras:
- SNMP v3 preferencialmente

Web/IoT:
- banner HTTP/TLS seletivo

Importante:
- ativa deve ser faseada e controlada;
- nao pode virar varredura agressiva continua sem governanca.

### Camada 3 — Agentes de endpoint
Serve para dar profundidade que a rede nao entrega.

#### 3.1 Wazuh Agent
Tecnologia recomendada:
- Wazuh Agent como base de endpoint

O que ele oferece oficialmente:
- log data collection;
- file integrity monitoring;
- threat detection;
- system inventory;
- incident response;
- canal quase em tempo real com o manager.

O modulo `syscollector` entrega:
- inventario de sistema;
- software/pacotes;
- hardware;
- dados consultaveis por API/indexer.

Referencias:
- [Wazuh agent](https://documentation.wazuh.com/current/user-manual/agent/index.html)
- [Wazuh system inventory how it works](https://documentation.wazuh.com/current/user-manual/capabilities/system-inventory/how-it-works.html)
- [Wazuh system inventory configuration](https://documentation.wazuh.com/current/user-manual/capabilities/system-inventory/configuration.html)

#### 3.2 Sysmon no Windows
Tecnologia recomendada:
- Sysmon como fonte de eventos de processo/logon/rede em Windows

O que a Microsoft documenta:
- process creation com command line;
- hashes de binarios;
- session GUID;
- network connections;
- file creation;
- driver/DLL load;
- configuracao dinamica.

Importante:
- Sysmon nao analisa nem bloqueia;
- ele produz evento, que precisa ser encaminhado para uma camada de coleta.

Referencias:
- [Sysmon overview](https://learn.microsoft.com/en-us/sysinternals/downloads/sysmon)
- [Enable and configure Sysmon](https://learn.microsoft.com/en-us/windows/security/operating-system-security/sysmon/how-to-enable-sysmon)

#### 3.3 Windows Event Forwarding
Alternativa complementar ou transitoria:
- Windows Event Collector / WEF

Uso:
- encaminhar eventos Windows para um coletor central via WS-Management;
- pode ser util quando ainda nao houver agente padronizado em toda a base.

Limite:
- nao substitui inventario rico de endpoint;
- escala e governanca exigem cuidado.

Referencias:
- [Windows Event Collector](https://learn.microsoft.com/en-us/windows/win32/wec/windows-event-collector)
- [Events via WinRM](https://learn.microsoft.com/en-us/windows/win32/winrm/events)

### Camada 4 — Fontes de controle e enriquecimento
Essas fontes nao descobrem tudo sozinhas, mas aumentam muito a qualidade do ativo canônico.

Fontes recomendadas:
- DHCP
- DNS
- AD / LDAP
- GLPI
- VMware/vCenter
- controladores Wi-Fi
- NAC
- firewalls
- APIs de switches/roteadores quando houver

#### GLPI
Novo papel:
- ownership;
- contexto organizacional;
- historico;
- dados de hardware/software;
- tickets;
- usuario atribuido;
- campos manuais e administrativos.

O proprio ecossistema GLPI documenta:
- descoberta de rede e inventory plugin;
- inventario por SNMP;
- equipamentos de rede e printers com network ports e componentes;
- reconciliacao por regras de negocio.

Referencias:
- [GLPI inventory FAQ](https://help.glpi-project.org/faq/inventory)
- [GLPI Inventory plugin](https://help.glpi-project.org/doc-plugins/plugins-glpi/glpi-inventory)
- [GLPI network equipments](https://help.glpi-project.org/documentation/modules/assets/network-equipments)
- [GLPI printers](https://help.glpi-project.org/documentation/modules/assets/printers)
- [GLPI SNMP credentials](https://help.glpi-project.org/documentation/tabs/common_fields/snmp_credentials)

## O que significa "coletar tudo"

### O que e possivel coletar
Para cada ativo, o objetivo deve ser acumular observacoes de tipos diferentes:

- IPs vistos
- MACs vistos
- hostnames/FQDNs vistos
- portas e protocolos observados
- DHCP fingerprint e lease history
- DNS names
- switch/porta/VLAN
- SSID/AP/controlador Wi-Fi
- fabricante/modelo
- serial/BIOS serial
- usuario observado
- usuario atribuido
- software
- antivirus
- vulnerabilidades
- tickets
- eventos de logon
- eventos de processo
- conexoes de rede
- historico de presenca
- origem das evidencias

### O que nao e possivel prometer com uma unica fonte
Nao existe um mecanismo unico que descubra:
- dispositivos silenciosos;
- dispositivos que nao passam pelo ponto observado;
- equipamentos atras de NAT sem contexto;
- VMs efemeras isoladas;
- ativos desligados ou fora da rede no momento;
- ownership humano correto em 100% dos casos.

Por isso o modelo certo e:
- descoberta multicamada;
- reconciliacao posterior;
- score de confianca por atributo.

## Modelo de Dados Recomendado para o XDR

### Princípio
Separar "observacao" de "ativo canônico".

### 1. Observacoes brutas
Cada fonte gera observacoes independentes:
- `network_observation`
- `endpoint_observation`
- `controlplane_observation`

Cada observacao precisa guardar:
- `source_type`
- `source_system`
- `observed_at`
- `tenant`
- `site`
- `segment`
- `environment`
- `raw_ref`
- `match_status`

### 2. Identificadores do ativo
Em vez de um unico campo `name/ip`, manter uma tabela de identificadores:
- MAC
- IP
- hostname
- fqdn
- serial
- bios_serial
- glpi_id
- wazuh_agent_id
- snmp_sysname
- snmp_sysobjectid
- dhcp_client_id

Cada identificador precisa ter:
- tipo
- valor normalizado
- fonte
- primeiro visto
- ultimo visto
- confianca

### 3. Ativo canônico
O ativo canônico passa a ser uma entidade consolidada por evidencias.

Campos recomendados:
- `asset_id`
- `asset_class`
- `canonical_name`
- `primary_ip`
- `primary_mac`
- `manufacturer`
- `model`
- `serial`
- `site`
- `segment`
- `source_of_truth_state`
- `status`
- `first_seen`
- `last_seen`
- `last_network_seen`
- `last_endpoint_seen`
- `confidence_score`

### 4. Enriquecimentos
Separar enriquecimento por dominio:
- `asset_inventory_glpi`
- `asset_endpoint_inventory`
- `asset_network_profile`
- `asset_vuln_profile`
- `asset_ticket_profile`

### 5. Ligacoes
Guardar relacoes explicitamente:
- `asset <-> identity`
- `asset <-> switch_port`
- `asset <-> vlan`
- `asset <-> monitor`
- `asset <-> software`
- `asset <-> ticket`

## Stack Recomendada para o XDR

### Camada central mantida
Manter:
- FastAPI
- Postgres
- Redis
- OpenSearch
- Data Prepper
- React/Vite

### Papel novo do OpenSearch/Data Prepper
OpenSearch:
- armazenamento de telemetria observacional;
- busca e analise;
- retenção separada por dominio.

Data Prepper:
- ingestao;
- normalizacao;
- fan-in de pipelines.

Mas ha um detalhe importante:
- Data Prepper nao e, por si so, o coletor universal de tudo.
- Ele recebe bem `http`, `file`, `kafka`, `otlp` e outras fontes suportadas oficialmente.
- Para NetFlow/IPFIX, DHCP, SNMP, syslog, APIs de infraestrutura e WEF, quase sempre sera necessario um coletor/normalizador anterior ou um adaptador proprio.

Referencias:
- [Data Prepper sources](https://docs.opensearch.org/latest/data-prepper/pipelines/configuration/sources/sources/)
- [Data Prepper HTTP source](https://docs.opensearch.org/latest/data-prepper/pipelines/configuration/sources/http/)
- [Data Prepper Kafka source](https://docs.opensearch.org/latest/data-prepper/pipelines/configuration/sources/kafka/)
- [Data Prepper OTLP source](https://docs.opensearch.org/latest/data-prepper/pipelines/configuration/sources/otlp-source/)
- [Data Prepper file source](https://docs.opensearch.org/latest/data-prepper/pipelines/configuration/sources/file/)

### Papel do OpenTelemetry Collector
Recomendacao:
- introduzir OpenTelemetry Collector como camada de adaptacao e roteamento quando a telemetria sair do modo laboratorio.

Por que:
- arquitetura padrao de `receivers -> processors -> exporters`;
- unifica formatos;
- pode operar como agente ou gateway;
- reduz o acoplamento entre produtores e OpenSearch/Data Prepper.

Referencias:
- [OpenTelemetry Collector](https://opentelemetry.io/docs/collector/)
- [OpenTelemetry Collector architecture](https://opentelemetry.io/ja/docs/collector/architecture/)

## Arquitetura Alvo Recomendada

```text
Fontes de rede
- NetFlow/IPFIX
- Zeek
- Suricata
- DHCP
- ARP/ND
- CAM/LLDP/CDP
- Wi-Fi/VPN/NAC
        |
        v
Coletores/Adaptadores
- exporters
- APIs
- scripts/agents
- OTel Collector quando aplicável
        |
        v
Ingestão
- Kafka opcional
- Data Prepper
        |
        v
OpenSearch
- xdr-flow-*
- xdr-nsm-*
- xdr-endpoint-*
- xdr-controlplane-*
        |
        v
Backend XDR
- asset discovery orchestrator
- identity resolver
- canonical asset builder
- telemetry correlation
- SOC rules
        |
        v
Postgres
- asset_canonic
- identifiers
- observations
- enrichments
- relations
```

## Fases Recomendadas

### Fase 1 — Descoberta minima confiavel
Objetivo:
- parar de depender do GLPI para saber que o ativo existe.

Entregas:
- ingestao de flow do core;
- ingestao de Zeek/Suricata em 1 ou 2 segmentos criticos;
- mapa `IP/MAC/hostname` por observacao;
- `asset_observation` e `asset_identifier`;
- separacao obrigatoria `lab/prod`.

### Fase 2 — Cobertura de controle
Entregas:
- DHCP leases;
- DNS;
- CAM/ARP;
- controladores Wi-Fi;
- VPN;
- SNMP de switches/printers;
- classe `network_device` e `printer` no modelo operacional.

### Fase 3 — Endpoint depth
Entregas:
- Wazuh Agent por ondas;
- Sysmon em Windows;
- inventario de endpoint;
- heartbeat real;
- sessao `identity <-> asset`.

### Fase 4 — Enriquecimento e consolidacao
Entregas:
- GLPI como enrichment;
- tickets;
- ownership;
- software/vuln merge;
- score de confianca;
- limpeza e deduplicacao em cima da base ja observada.

## Regras Decisivas

### 1. GLPI deixa de criar o ativo
GLPI so enriquece ou confirma ativo.

### 2. Nenhum identificador sozinho pode ser fonte unica de verdade
Especialmente:
- hostname
- IP
- username

Todos precisam de:
- score;
- fonte;
- janela temporal;
- regra de conflito.

### 3. Todo dado de descoberta precisa ser temporal
Guardar sempre:
- `first_seen`
- `last_seen`
- `source`
- `environment`

### 4. Todo KPI precisa dizer de qual universo fala
Exemplos:
- assets observados em 24h
- assets inventariados
- assets enriquecidos por GLPI
- assets com heartbeat endpoint
- assets vistos em flow

## O que ja existe no workspace e pode ser aproveitado

### `asset-hunter-lab`
Ja ha experimentos locais com:
- TCP/socket scan
- Scapy
- SNMP
- WMI via `impacket`
- listener DHCP

Valor:
- prova de viabilidade;
- conhecimento do ambiente;
- artefatos que podem virar adaptadores da camada de descoberta ativa.

Limite:
- isso hoje e laboratorio;
- nao substitui um plano operacional de descoberta com observacao passiva, controle-plane e agentes.

## Decisao Recomendada

### Direcao principal
Construir o XDR com descoberta primaria baseada em:
1. rede observada;
2. endpoint observado;
3. fontes de controle de rede;
4. enriquecimento posterior por GLPI.

### Stack recomendada
- OpenSearch + Data Prepper mantidos
- OTel Collector introduzido como gateway/adaptador
- Wazuh Agent + Sysmon para endpoint
- NetFlow/IPFIX + Zeek + Suricata para rede
- DHCP/DNS/CAM/ARP/SNMP como control-plane discovery
- GLPI rebaixado para enrichment

## Conclusao
Se o objetivo e "ver tudo que trafega na rede", o caminho certo nao e melhorar o sync do GLPI primeiro.

O caminho certo e:
- observar a rede diretamente;
- observar o endpoint diretamente;
- construir uma base canônica por evidencias;
- e so depois anexar GLPI, tickets, ownership e historico.

Isso inverte corretamente a logica:
- primeiro descobrir;
- depois entender;
- depois limpar;
- depois correlacionar;
- depois operar.
