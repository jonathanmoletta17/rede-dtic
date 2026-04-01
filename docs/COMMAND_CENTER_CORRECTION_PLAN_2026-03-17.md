# Plano de Correcao do Command Center

Data: 2026-03-17

## Objetivo

Corrigir a tela `Command Center` para que ela pare de sugerir cobertura dinamica de rede quando na pratica esta exibindo principalmente inventario canonico herdado do GLPI, e para que passe a mostrar o estado real da descoberta observada e da coleta operacional.

## Diagnostico executivo

O comportamento atual nao esta correto para a expectativa de produto.

Ele esta tecnicamente coerente com o contrato implementado hoje, mas esse contrato nao atende ao objetivo solicitado de mostrar "todos os ativos possiveis trafegando na rede".

Hoje a tela mistura tres mundos diferentes:

1. Inventario canonico de produto
2. Descoberta observada por telemetria
3. Descoberta ativa por scan

Esses tres mundos nao estao separados visualmente nem sustentados pelo mesmo pipeline.

## Evidencias coletadas

### 1. Os cards principais usam inventario canonico, nao descoberta viva

`GET /api/v1/dashboard` calcula:

- `total_assets` a partir de `xdr_asset`
- `total_monitors` a partir de `xdr_monitor`

Referencia:

- [/home/workbench/code/apps/xdr-platform/backend/app/api/v1/dashboard.py](/home/workbench/code/apps/xdr-platform/backend/app/api/v1/dashboard.py)

### 2. O inventario de ativos e majoritariamente GLPI

Snapshot do banco:

- `xdr_asset = 838`
- `glpi_dtic = 829`
- `nao GLPI = 9`
- `sinteticos excluidos = 8`
- UI final = `830`

Ou seja, o card `Ativos` e quase totalmente um reflexo do inventario GLPI.

### 3. O card de monitores e totalmente herdado do GLPI

Snapshot do banco:

- `xdr_monitor = 870`
- `distinct asset_id = 507`
- `seen_24h = 0`
- `100%` dos monitores estao ligados a ativos `glpi_dtic`

Ou seja, o card `Monitores` nao representa monitores observados na rede agora; ele representa cadastro historico associado ao inventario GLPI.

### 4. A descoberta observada esta praticamente parada

Snapshot do banco:

- `xdr_observed_asset = 14`
- `xdr_observed_asset vistos em 24h = 0`
- `xdr_asset_observation = 63247`
- `xdr_asset_observation em 24h = 0`
- ultima observacao real = `2026-03-16 04:37:30+00`

Isso prova que a trilha de descoberta observada nao esta alimentando o produto com dados recentes.

### 5. O coletor esta vivo, mas vazio

`docker compose logs telemetry-collector` mostra repetidamente:

- `live_datagrams_received = 0`
- `live_documents_received = 0`
- `lines_read = 0`
- `status = no_new_documents`

para `dhcp`, `dns` e `flow`.

Ou seja, a pipeline esta de pe, mas nao recebe dados reais.

### 6. O ingest de observacao roda, mas sem novidade

`arq-worker` mostra:

- `run_observation_ingest`: `read = 0`, `created_observations = 0`, `created_assets = 0`
- `run_telemetry_ingest`: `read = 0`, `created_events = 0`

com cursores parados em `2026-03-15` / `2026-03-16`.

### 7. O scan ativo amplo nao existe em producao

O worker ainda declara:

- `scan_job ... placeholder - scan engine not yet ported`

e o endpoint `/api/v1/scans` bloqueia criacao se `SCAN_ENGINE_ENABLED=false`.

Referencia:

- [/home/workbench/code/apps/xdr-platform/backend/app/workers/arq_worker.py](/home/workbench/code/apps/xdr-platform/backend/app/workers/arq_worker.py)
- [/home/workbench/code/apps/xdr-platform/backend/app/api/v1/scans.py](/home/workbench/code/apps/xdr-platform/backend/app/api/v1/scans.py)

## Conclusao tecnica

Nao temos hoje uma plataforma que descubra "todos os ativos possiveis trafegando na rede".

Temos hoje:

1. Um inventario canonico fortemente baseado em GLPI
2. Uma trilha de telemetria e observacao instalada, mas sem entrada real recente
3. Um modulo de scan ainda nao portado

Por isso, a tela parece "parada": ela foi desenhada em cima de bases estaveis, enquanto a trilha de descoberta viva esta sem ingestao.

## O que precisa mudar na tela

### Principio 1: separar inventario de descoberta

O `Command Center` precisa ter dois blocos claros:

1. `Inventario Canonico`
2. `Descoberta Operacional`

Sem essa separacao, o usuario continua lendo um cadastro historico como se fosse descoberta de rede viva.

### Principio 2: parar de usar labels ambiguos

Trocas necessarias:

- `Ativos` -> `Ativos canonicos`
- `Monitores` -> `Monitores cadastrados`

Esses cards devem trazer subtitulo explicito:

- `fonte principal: GLPI`
- `nao representa dispositivos observados na rede em tempo real`

### Principio 3: adicionar cards de descoberta real

O topo da tela precisa incluir indicadores que mostrem o estado da coleta real:

- `Dispositivos observados 24h`
- `Observacoes de rede 24h`
- `Ultima observacao real`
- `Ativos com sinal 24h`
- `Coletores com trafego`
- `Coletores sem trafego`

### Principio 4: mostrar falha de coleta como falha de produto

Se `telemetry-collector` estiver com `live_datagrams_received=0` por janela prolongada, isso precisa aparecer como degradacao primaria da tela, nao apenas no diagnostico tecnico.

## Plano de correcao

### Wave 1 - Correcao de narrativa e KPIs

Objetivo: tornar a tela honesta e util imediatamente.

Mudancas:

1. Separar o topo em duas secoes:
   - `Inventario Canonico`
   - `Descoberta Operacional`
2. Renomear cards ambiguos:
   - `Ativos (base global)` -> `Ativos canonicos`
   - `Monitores` -> `Monitores cadastrados`
3. Adicionar novos cards operacionais:
   - `Dispositivos observados 24h`
   - `Observacoes 24h`
   - `Ultima observacao real`
   - `Coletores com trafego`
   - `Coletores sem trafego`
4. Mostrar a origem dos dados em subtitulos:
   - `GLPI`
   - `telemetria prod`
   - `AD`
5. Tornar o banner mais duro:
   - se nao houver observacao em 24h, declarar explicitamente `descoberta operacional parada`

Critério de aceite:

- o usuario consegue distinguir em 5 segundos o que e cadastro e o que e observacao real

### Wave 2 - Expor descoberta observada no produto

Objetivo: fazer a tela responder ao que a rede esta mostrando.

Mudancas:

1. Criar resumo no backend para observacao:
   - `observed_assets_24h`
   - `observed_assets_total`
   - `asset_observations_24h`
   - `last_observation_at`
   - `collectors_with_traffic`
   - `collectors_without_traffic`
2. Incluir origem por tipo:
   - `dhcp`
   - `dns`
   - `flow`
3. Expor `last_document_at` por coletor, nao apenas heartbeat
4. Parar de esconder fontes legadas no resumo principal quando elas forem relevantes para explicar o gap

Critério de aceite:

- a tela muda quando a telemetria muda, mesmo sem alteracao em `xdr_asset`

### Wave 3 - Restaurar ingestao viva

Objetivo: fazer a trilha de descoberta voltar a produzir dados recentes.

Acoes:

1. Conectar fontes reais aos listeners:
   - UDP `2055` para flow
   - UDP `5514` para dhcp
   - UDP `5515` para dns
2. Validar datagramas reais chegando no coletor
3. Validar documentos novos no OpenSearch
4. Validar `run_observation_ingest` criando observacoes novas
5. Validar crescimento de `xdr_observed_asset`

Critério de aceite:

- `live_datagrams_received > 0`
- `created_observations > 0`
- `observed_assets_24h > 0`

### Wave 4 - Discovery amplo de verdade

Objetivo: aproximar o produto da expectativa de "todos os ativos possiveis da rede".

Isso exige decidir uma das trilhas abaixo:

1. Portar de fato o scan engine do produto
2. Integrar um motor externo de discovery com melhor cobertura

Com base no estudo anterior, o caminho recomendado e:

- `GLPI Agent` para inventario incremental
- `Netdisco` para rede L2/L3
- `Wazuh` para endpoint e eventos Windows
- `Zeek/Suricata/ntopng` para visibilidade passiva

O `Command Center` nao deve prometer discovery amplo antes dessa trilha existir de fato.

## Recomendacao objetiva

A correcao deve seguir esta ordem:

1. Corrigir a tela imediatamente para separar cadastro de observacao
2. Expor KPIs reais de observacao
3. Restaurar entrada real dos coletores
4. So depois perseguir crescimento de inventario por discovery amplo

Se pularmos a etapa 1 e 2, a tela continuara enganando. Se pularmos a etapa 3, a tela nova continuara honesta, mas vazia. Se pularmos a etapa 4, nunca vamos chegar no objetivo de cobertura abrangente.

## Decisao proposta

Decisao recomendada para a proxima rodada:

- aprovar `Wave 1 + Wave 2` como correcoes imediatas da tela
- abrir uma trilha operacional separada para `Wave 3`
- tratar `Wave 4` como evolucao de arquitetura, nao como simples bugfix de frontend
