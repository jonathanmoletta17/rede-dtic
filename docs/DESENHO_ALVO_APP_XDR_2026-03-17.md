# Desenho Alvo do App XDR 2026-03-17

Data: `2026-03-17`  
Base: assessment + stack alvo definida

## 1. Principios de produto

O app deve obedecer a cinco principios:

1. nao prometer dado que nao existe;
2. separar operacao de diagnostico;
3. mostrar fonte e frescor de cada KPI;
4. privilegiar fluxos de decisao, nao paginas decorativas;
5. organizar navegacao por dominio operacional, nao por tabela interna.

## 2. Navegacao alvo

```mermaid
flowchart TD
  Root["XDR Platform"]
  Root --> Exec["Operacao"]
  Root --> Identity["Identidade e Acesso"]
  Root --> Asset["Ativos e Endpoint"]
  Root --> Network["Rede e Descoberta"]
  Root --> Service["Service Desk"]
  Root --> Platform["Diagnostico da Plataforma"]

  Exec --> ExecCC["Command Center"]
  Exec --> ExecCoverage["Cobertura e Frescor"]

  Identity --> IdentityOverview["Identity Security"]
  Identity --> IdentityTimeline["User Timeline"]
  Identity --> Lockouts["Falhas e Lockouts"]

  Asset --> AssetInventory["Inventario de Ativos"]
  Asset --> EndpointPosture["Endpoint Posture"]
  Asset --> Asset360["Asset 360"]

  Network --> Discovery["Network Discovery"]
  Network --> NetworkDevices["Dispositivos de Rede"]
  Network --> Traffic["Traffic and Sensors"]

  Service --> Tickets["Incident Insights"]
  Service --> RootCause["Correlacao de Causa Raiz"]

  Platform --> Telemetry["Source Health"]
  Platform --> Pipelines["Pipeline Health"]
  Platform --> Rules["Context Map and Rules"]
```

## 3. Modulos e paginas

## 3.1 Operacao

### `Command Center`

Objetivo:

- resumo executivo verdadeiro do ambiente operacional.

KPIs:

- ativos totais do inventario
- ativos com sinal 24h
- ativos online 30m
- identidades ativas
- contas bloqueadas 24h
- chamados abertos por bucket
- sensores saudaveis / degradados

Obrigatorio mostrar:

- ultima atualizacao
- fonte primaria de cada KPI
- janela de calculo

### `Cobertura e Frescor`

Objetivo:

- responder por que os numeros estao ou nao estao mudando.

KPIs:

- coverage por subnet/site/segment
- freshness por fonte
- unknown assets
- inventario sem sinal
- sinal sem inventario

## 3.2 Identidade e Acesso

### `Identity Security`

Objetivo:

- visao de risco e saude de contas.

Blocos:

- top falhas de logon
- contas bloqueadas
- sucesso apos varias falhas
- contas sem logon > 90 dias
- service accounts com comportamento suspeito

### `User Timeline`

Objetivo:

- linha do tempo operacional por usuario.

Eventos minimos:

- logon success
- failed logon
- lockout
- password change/reset
- endpoint seen
- ticket opened/resolved

### `Falhas e Lockouts`

Objetivo:

- operacao focada em autenticacao.

Visoes:

- por usuario
- por host
- por DC
- por hora/dia

## 3.3 Ativos e Endpoint

### `Inventario de Ativos`

Objetivo:

- base canonica de ativos com ownership, estado e cobertura.

Colunas minimas:

- nome
- hostname
- IP principal
- serial
- fabricante/modelo
- owner
- ultima telemetria
- status operacional
- ticket aberto relacionado

### `Endpoint Posture`

Objetivo:

- mostrar saude de endpoint e lacunas operacionais.

Blocos:

- endpoint sem heartbeat
- antivirus inativo
- inventario desatualizado
- sistema operacional sem refresh
- agentes ausentes

### `Asset 360`

Objetivo:

- tela unica de ativo.

Secoes:

- identidade administrativa do ativo
- postura de endpoint
- interfaces e attachments de rede
- timeline de eventos
- chamados
- softwares
- correlacoes

## 3.4 Rede e Descoberta

### `Network Discovery`

Objetivo:

- comparar inventario X descoberta real.

Blocos:

- ativos fora do GLPI
- ativos do GLPI sem sinal
- dispositivos SNMP nao classificados
- coverage por subnet

### `Dispositivos de Rede`

Objetivo:

- foco em switch, router, AP, printer e device gerenciado.

Blocos:

- vendor/model
- sysName/sysDescr
- MAC/VLAN/porta
- uplinks e vizinhanca

### `Traffic and Sensors`

Objetivo:

- visao operacional dos sensores de rede e dos maiores falantes.

Blocos:

- sensores por site
- freshness
- top hosts por trafego
- talks to IOC
- flows/conn por segmento

## 3.5 Service Desk

### `Incident Insights`

Objetivo:

- transformar tickets em sinal operacional.

Blocos:

- chamados por bucket
- recorrencia por usuario
- recorrencia por ativo
- backlog por segmento/site
- taxa de reabertura

### `Correlacao de Causa Raiz`

Objetivo:

- juntar ativo, identidade, evento e chamado.

Regras de correlacao:

- ticket + account lockout
- ticket + host sem heartbeat
- ticket + subnet degradada
- ticket + device de rede com erro

## 3.6 Diagnostico da Plataforma

### `Source Health`

Objetivo:

- visao tecnica das fontes.

Regra:

- aqui sim pode existir visao `prod/lab`, porque e diagnostico.

### `Pipeline Health`

Objetivo:

- frescor, lag, ultimo batch, ultimos erros.

### `Context Map and Rules`

Objetivo:

- governar `site`, `segment`, `tenant`, `classification_basis`.

## 4. O que sai da navegacao principal

Itens que nao devem mais existir como paginas independentes de produto:

- `SOC Console` generico sem maturidade de evento;
- `Correlation` como pagina solta de modelo legado;
- qualquer seletor de ambiente fora de `Diagnostico da Plataforma`;
- qualquer pagina centrada em placeholder ou tabela interna.

## 5. Contratos de dados por tela

## 5.1 Contrato basico

Toda tela deve declarar:

- `inventory_scope`
- `operational_scope`
- `time_window`
- `last_refresh_at`
- `source_of_truth`

## 5.2 Contract examples

### `Command Center`

- inventario: `global`
- operacao: `prod`
- janela online: `30m`
- coverage: `24h`

### `Identity Security`

- estado de conta: `AD`
- eventos: `Wazuh/Windows`
- incidents: `GLPI + XDR correlation`

### `Network Discovery`

- base de rede: `Netdisco + GLPI Agent + Nmap`
- telemetria: `Zeek/Suricata/ntopng`

## 6. Estados visuais obrigatorios

Cada pagina deve ter:

1. `healthy`
2. `degraded`
3. `stale`
4. `partial_data`
5. `no_source`

Exemplo:

- se `Identity Security` estiver sem refresh LDAP recente, a tela nao mostra apenas zeros; ela mostra estado `partial_data` com causa.

## 7. Definicao de KPIs oficiais

### Produto

- `total_assets`: ativos canonicos
- `assets_with_signal_24h`: ativos com qualquer sinal operacional valido
- `online_assets_30m`: ativos com heartbeat/sinal dentro da janela
- `active_identities`: contas ativas de AD
- `lockouts_24h`: contas com lockout no periodo
- `open_tickets_auth`: chamados abertos bucket autenticacao

### Diagnostico

- `healthy_sources`
- `stale_sources`
- `offline_sources`
- `lag_seconds`
- `minutes_since_last_new_doc`
- `minutes_since_last_success`

## 8. Roteiros de usuario que o app deve suportar

### Roteiro 1: usuario com problema de senha

1. abrir `Identity Security`
2. localizar usuario com falhas
3. abrir `User Timeline`
4. ver eventos `4625/4740`
5. ver host associado
6. ver tickets GLPI relacionados

### Roteiro 2: ativo sem sinal

1. abrir `Cobertura e Frescor`
2. localizar asset sem sinal
3. abrir `Asset 360`
4. verificar Wazuh heartbeat
5. verificar rede/attachment
6. verificar ticket aberto

### Roteiro 3: problema de rede

1. abrir `Traffic and Sensors`
2. ver sensor/subnet degradada
3. abrir `Dispositivos de Rede`
4. identificar switch/AP/porta afetada
5. cruzar com backlog em `Incident Insights`

## 9. Copy e linguagem oficial

Palavras permitidas somente quando houver fonte real:

- `AD`
- `account lockout`
- `logon failure`
- `endpoint posture`
- `network device`
- `IOC communication`

Palavras proibidas sem fonte:

- `monitoramento AD` sem coletor LDAP/Windows ativo
- `tempo real` quando a pipeline estiver stale
- `XDR completo` quando o modulo e parcial

## 10. Resultado esperado

O app deixa de ser uma vitrine de tabelas e passa a ser:

- uma superficie de decisao operacional;
- com separacao clara entre produto e diagnostico;
- e com contratos de dados explicitos por pagina.

Esse e o desenho alvo oficial da aplicacao.
