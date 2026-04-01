# Wave 1 Product Reset and Validation - 2026-03-17

## Objetivo

Executar a primeira rodada real de limpeza/refatoracao do `xdr-platform` para:

- parar de misturar inventario de produto com ativos sinteticos/manual de diagnostico
- expor a verdade operacional do dado em vez de prometer cobertura AD/XDR inexistente
- reorganizar a interface para o desenho alvo definido no estudo
- validar API, build, testes e a interface real em `http://localhost:5173`

## Mudancas aplicadas

### Backend

- filtro de produto aplicado em `dashboard`, `assets`, `metrics`, `correlation` e `telemetry coverage`
- ativos sinteticos/manual deixam de contaminar:
  - totais executivos
  - lista de ativos
  - cobertura telemetrica
  - correlacao identity-asset
- novos endpoints:
  - `GET /api/v1/metrics/data-quality`
  - `GET /api/v1/metrics/service-desk`
- `dashboard` passou a expor:
  - `excluded_synthetic_assets`
  - `assets_without_ip`
  - `identity_ad_coverage_pct`
  - `linked_tickets_pct`
- `operational_health` do dashboard passou a usar base `audit` para nao ocultar fontes offline historicas

### Frontend

- sidebar reorganizada para o desenho alvo:
  - `Command Center`
  - `Cobertura`
  - `Ativos`
  - `Identidade e Acesso`
  - `Deteccoes`
  - `Service Desk`
  - `Diagnostico`
  - `Busca`
- novas paginas:
  - `Coverage.tsx`
  - `ServiceDesk.tsx`
- `CommandCenter` agora mostra:
  - ativos de produto
  - sinteticos excluidos
  - ativos sem IP
  - cobertura AD
  - linkage de tickets
- `Identities` deixou de se vender como monitoramento AD completo e passou a mostrar banner de cobertura AD parcial
- `Telemetry` passou a abrir em `Audit` por padrao e manteve `lab/prod` apenas como diagnostico tecnico
- `Alerts` e `Correlation` foram rebaixadas para narrativas mais honestas

## Validacao automatizada

### Backend

Comando:

```bash
cd /home/workbench/code/apps/xdr-platform/backend
PYTHONPATH=. python3 -m pytest tests/test_product_scope_api.py -q
```

Resultado:

- `8 passed`

Cobertura desta bateria:

- dashboard com `inventory_scope=global` e `operational_scope=prod`
- assets/detail em `prod` mesmo quando `lab` e solicitado
- ocultacao de ativos sinteticos
- endpoints novos de `data-quality` e `service-desk`
- telemetria continua environment-aware apenas nos endpoints diagnosticos

### Frontend

Comandos:

```bash
cd /home/workbench/code/apps/xdr-platform/frontend
source ~/.nvm/nvm.sh
nvm use
npm test
npm run build
```

Resultado:

- `3 passed` no Vitest
- build Vite/TypeScript concluido com sucesso

## Validacao em runtime real

Runtime validado:

- frontend: `http://localhost:5173`
- backend: `http://localhost:8099`

### API observada

#### `GET /api/v1/dashboard`

- `total_assets=830`
- `excluded_synthetic_assets=8`
- `assets_without_ip=41`
- `identity_ad_coverage_pct=0.0`
- `linked_tickets_pct=0.0`
- `operational_health.offline_sources=11`

#### `GET /api/v1/metrics/data-quality`

- `total_assets=830`
- `synthetic_assets_excluded=8`
- `assets_without_ip=41`
- `identities_with_dn=0`
- `identities_with_last_logon=0`
- `linked_asset_tickets=0`
- `linked_requester_tickets=0`

#### `GET /api/v1/metrics/service-desk`

- `total_tickets=4052`
- `open_tickets=138`
- `linked_asset_pct=0.0`
- `linked_requester_pct=0.0`
- buckets:
  - `other=2775`
  - `auth=749`
  - `device=392`
  - `network=136`

### Interface observada

#### Command Center

Confirmado no browser:

- titulo correto: `Command Center`
- banner operacional mostra `offline=11`
- cards exibem:
  - `Ativos (base global)=830`
  - `AD coverage=0%`
  - `Ticket linkage=0%`
  - `Sinteticos excluidos=8`
  - `Ativos sem IP=41`

#### Cobertura

Confirmado no browser:

- pagina nova carregando em `/coverage`
- cards:
  - `Ativos de produto=830`
  - `Sinal prod 24h=0`
  - `Cobertura AD=0%`
  - `Offline sources=11`
- qualidade do dado:
  - `Identidades com DN=0/1449`
  - `Tickets com asset_id=0/4052`
- gaps:
  - `core sem sinal=314`
  - `unknown sem sinal=516`

#### Service Desk

Confirmado no browser:

- pagina nova carregando em `/service-desk`
- cards:
  - `Tickets=4052`
  - `Abertos=138`
  - `Ligados a ativos=0%`
  - `Ligados a identidades=0%`
- buckets e tickets recentes renderizados

#### Identidade e Acesso

Confirmado no browser:

- banner explicito:
  - `AD ainda nao sustenta narrativa completa de identidade`
- metricas:
  - `Cobertura DN=0%`
  - `Ultimo logon=0%`

#### Diagnostico

Confirmado no browser:

- pagina abre em `Audit`
- seletor `lab/prod` permanece apenas nesta tela
- `Sources=11`
- `Offline=11`
- heartbeats offline exibidos nominalmente

## Leitura final desta rodada

O produto agora esta mais honesto e util do que antes:

- para de esconder ativos sinteticos no inventario executivo
- para de sugerir cobertura AD inexistente
- passa a mostrar, com numeros, que o problema atual e falta de ingestao/correlacao e nao uma "interface travada"
- separa produto de diagnostico tecnico de forma visivel na navegacao

## Limites ainda abertos

- cobertura AD continua `0%` porque nao existe ingestao AD real nesta base
- linkage de tickets continua `0%` porque `xdr_ticket` segue sem `asset_id` e `requester_identity_id`
- cobertura operacional continua `0%` em `prod`
- `Correlation` segue existente como visao tecnica/legada, nao como contrato principal

## Proxima wave recomendada

1. Implementar ingestao AD real ou remover de vez qualquer semantica AD profunda da plataforma.
2. Atacar correlacao de tickets com ativos/identidades.
3. Separar ativos `unknown` sem contexto e criar pipeline de classificacao confiavel.
4. Redesenhar `Asset 360` e `Identity Detail` com foco em verdade de dado, nao em promessas XDR genericas.
