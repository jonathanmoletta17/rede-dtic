# Relatorio de Prontidao para Correcao em Producao - Expansao de Coleta

Data: **2026-03-15**  
Modo: **pesquisa, estudo e experimento controlado**, sem alteracao de codigo.

## 1) Pergunta central

Temos base tecnica suficiente para corrigir producao de forma limpa e expandir coleta para muito alem de 800 ativos?

Resposta curta: **temos parte da base pronta**, mas ainda faltam pre-condicoes operacionais essenciais (principalmente continuidade real de feed e qualidade de inventario IP).

## 2) Experimentos executados nesta rodada

### E1 - Injecao UDP DHCP/DNS de ativo fora do inventario
- Acao: envio de syslog DHCP e DNS para `udp/5514` e `udp/5515` com ativo sintetico (`10.88.77.66`, `exp-new-device`).
- Objetivo: validar cadeia `collector -> Data Prepper -> OpenSearch -> observation_ingest -> placeholder asset`.
- Resultado:
  - Documento entrou em OpenSearch (`xdr-dhcp-telemetry` e `xdr-dns-telemetry`).
  - `xdr_observed_asset` e `xdr_observed_asset_link` foram criados.
  - Placeholder em `xdr_asset` foi criado automaticamente via observacao (`created_placeholder_asset`).
- Conclusao: **capacidade observed-first existe e funciona** quando chega sinal novo.

### E2 - Injecao de Flow via endpoint Data Prepper
- Acao: POST HTTP em `:2021/flow` com ativo sintetico (`10.88.77.67`, `exp-flow-device`).
- Objetivo: validar trilha de flow com criacao de observacao e placeholder.
- Resultado:
  - Documento entrou em `xdr-flow-telemetry`.
  - Observacao e placeholder asset foram criados.
  - Fonte `flow` ficou `healthy` imediatamente apos o evento.
- Conclusao: **pipeline de flow funciona quando recebe dados novos**.

### E3 - Verificacao de continuidade real (sem replay/injecao)
- Acao: dois snapshots de contagem OpenSearch com intervalo de 90s.
- Resultado: `delta=0` para `xdr-flow-telemetry`, `xdr-dhcp-telemetry`, `xdr-dns-telemetry`.
- Conclusao: **nao ha alimentacao continua real** no estado atual.

### E4 - Higienizacao de experimento
- Todos os registros sinteticos inseridos em E1/E2 foram removidos de:
  - OpenSearch (`delete_by_query`)
  - PostgreSQL (`xdr_asset`, `xdr_asset_observation`, `xdr_observed_asset`, `xdr_observed_asset_link`, `xdr_asset_identifier`, `xdr_event`).
- Baseline restaurada:
  - `total_assets=830`
  - `observed_assets_total=0`
  - `coverage_24h=37.5% (311/830)`.

## 3) O que esta validado tecnicamente (temos)

1. **Ingestao multiponto existe e esta funcional**
- Coletores UDP ativos para `flow(2055)`, `dhcp(5514)`, `dns(5515)`.
- Parsers implementados para DHCP ISC/CSV, DNS BIND/syslog e NetFlow/IPFIX.
- Data Prepper roteando para indices dedicados em OpenSearch.

2. **Backend de observacao consegue materializar novos ativos**
- Matching por IP/MAC/hostname.
- Quando `unresolved` em `prod` e com sinal suficiente, cria placeholder asset.
- Persistencia de trilha (`AssetObservation`, `ObservedAsset`, `ObservedAssetLink`).

3. **UI e APIs operacionais respondem**
- Dashboard/Telemetry/SOC atualizam com dados recebidos.
- Contratos de telemetria ativos (`status`, `sources`, `coverage`, `pipeline-metrics`, `ntp-incidents`, `context-map`).

## 4) O que falta de fato para qualidade total (ainda nao temos)

1. **Feed continuo de fontes reais de infraestrutura**
- Sem fluxo constante de core/firewall/roteadores e forwarders DNS/DHCP, cobertura nao escala.
- Hoje houve validacao de capacidade, mas sem continuidade operacional sustentada.

2. **Qualidade de inventario IP**
- Inventario atual: `337 IPv4`, `452 fe80`, `41 vazio`.
- Os `493` sem IPv4 operacional explicam `unclassified_assets=493` e teto da cobertura atual.

3. **Escopo GLPI limitado a computadores**
- Coleta GLPI atual nao traz outras classes como entidades de ativo operacional de rede nesta trilha.
- Isso limita crescimento por inventario passivo.

4. **Scan engine ainda nao operacional**
- `SCAN_ENGINE_ENABLED=false` e worker de scan placeholder.
- Descoberta ativa em larga escala nao esta disponivel.

5. **Semantica de "fresh docs" precisa cuidado**
- `quality_status` pode ficar `healthy` por heartbeat recente mesmo sem fluxo continuo.
- `minutes_since_last_new_doc` para `flow` pode refletir cursor de pipeline de evento e nao necessariamente criacao real de novas observacoes.

## 5) Matriz de prontidao para correcao em producao

- **Pronto (verde)**
  - Parser/ingestao de DHCP, DNS e Flow.
  - Persistencia de observacao e criacao de placeholder.
  - Endpoints operacionais para diagnostico.

- **Parcial (amarelo)**
  - Cobertura observavel e segmentacao (`context_map`) existem, mas dependem de sinal real continuo.
  - KPI operacional pode ficar aparentemente saudavel com burst curto.

- **Nao pronto (vermelho)**
  - Coleta continua real para todas as fontes criticas.
  - Cobertura >=80% com estabilidade.
  - Descoberta ativa controlada em producao (scan real).

## 6) Checklist minimo antes de aplicar correcoes em producao

1. Fluxo real continuo ativo por pelo menos 24h em `flow`, `dhcp`, `dns`.
2. Validar `delta docs > 0` por fonte em janelas recorrentes (ex.: 5-10 min).
3. Expandir contexto por sensores/CIDRs reais de todos os segmentos alvo.
4. Tratar ativos sem IPv4 operacional (normalizacao e/ou fontes complementares de descoberta).
5. Definir politica operacional de placeholder (governanca, TTL, reconciliacao com inventario oficial).
6. Separar "saude de heartbeat" de "entrada de documentos novos" nos paineis de operacao.

## 7) Conclusao

A plataforma **ja tem capacidade tecnica para expandir** alem do inventario GLPI quando recebe telemetria real.  
O bloqueio atual nao e de tecnologia base, e sim de **operacao de fonte real continua + qualidade de dado de rede + governanca de descoberta ativa**.

Com essas pre-condicoes atendidas, as correcoes em producao podem ser executadas de forma limpa e com baixo risco.

