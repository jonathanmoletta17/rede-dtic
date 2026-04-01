# Plano Executivo de Refatoracao XDR - Status de Implementacao

Atualizado em: 2026-03-14  
Escopo deste ciclo: Fase 1 (P0) + parte da Fase 2 (P1) + travas operacionais para Fase 3.

## Entregas implementadas

1. Integridade multi-tenant
- `xdr_identity`: unicidade por `tenant + username`.
- `xdr_asset`: chave externa por `tenant + glpi_id`.
- `xdr_ticket`: chave externa por `tenant + glpi_id`.
- `xdr_asset_interface` e `xdr_asset_interface_ip`: unicidade por `tenant + glpi_id` (com backfill de tenant).

2. Tickets GLPI
- Campo `priority` adicionado em `xdr_ticket`.
- Sync corrigido com upsert idempotente por tenant.
- Resultado validado em base: tickets populando com prioridade.

3. Dedupe de rede (interfaces e IPs)
- Deduplicacao pre-upsert por `glpi_port_id` e `glpi_ip_id`.
- Upsert idempotente de `xdr_asset_interface` e `xdr_asset_interface_ip`.
- Migração limpa duplicatas legadas sem `glpi_id`.

4. Correlacao
- Regra principal agora correlaciona por `tenant + username` em `glpi_user` ou `contact`.
- Saneamento de correlacoes legadas cross-tenant antes de novos matches.

5. Contratos API (Fase 2 parcial)
- `GET /api/v1/assets`: `{ items, total, limit, offset }`.
- `GET /api/v1/metrics/identities`: `{ items, total, limit, offset }`.
- `GET /api/v1/alerts`: inclui `identity_id` e `asset_id` (com tenants associados).
- Endpoints publicados em `/api/v1` com `response_model` explicito.

6. Jobs e observabilidade de sync
- `run_glpi_sync_tenant(tenant)` criado no worker.
- `run_glpi_sync` mantido como agregador multi-tenant.
- Stage stats por dominio (`read/upserted/skipped/error`) logados no worker.

7. Frontend tenant-aware (identidades)
- Navegacao para detalhe de identidade com query `tenant`.
- Consumo de `full-profile` com `tenant` opcional.
- Ajustes nas telas: `Identities`, `Search`, `Correlation`, `Alerts`, `IdentityDetail`.

8. Trava operacional de scan
- `SCAN_ENGINE_ENABLED` (default `false`) para bloquear criacao de scans ate engine estar pronta.

## Backlog priorizado - status

| Prioridade | Item | Status |
|---|---|---|
| P0 | Colisao multi-tenant de identities | Concluido |
| P0 | Sync de tickets (`priority`) | Concluido |
| P0 | Duplicacao de interfaces/IP por interface | Concluido |
| P0 | Regra de correlacao (`glpi_user` + `contact`) | Concluido |
| P0 | Drift payload de alertas | Concluido |
| P1 | Sync GLPI por etapas idempotentes | Parcial (etapas e metricas por log; falta persistencia em tabela de job) |
| P1 | `response_model`/OpenAPI | Parcial avancado (publicados em `/api/v1`) |
| P1 | Paginacao padronizada nas listas principais | Parcial (assets + metrics/identities; expandir para outras listas) |
| P1 | Telemetria operacional de ingestao | Parcial (logs; falta dashboard persistente) |
| P2 | Ingestao real de eventos + regras de alerta | Nao iniciado neste ciclo |
| P2 | Scan engine minimo operacional | Nao iniciado neste ciclo (bloqueio explicito ativo) |
| P2 | UI de scans e coleta | Nao iniciado neste ciclo |

## Evidencias tecnicas (snapshot local)

1. Tickets com prioridade populada:
- `xdr_ticket`: 2000 registros `dtic` + 2000 `sis`, todos com `priority`.

2. Duplicacao de interfaces/IP:
- Duplicatas por `glpi_id` em interface: `0`.
- Duplicatas por `glpi_id` em IP: `0`.
- Razao de duplicacao de interface: `0.0000%`.

3. Consistencia KPI correlacao:
- `metrics/summary.identities.unmapped == mismatches.active_users_without_assets`.
- `metrics/summary.assets.unmapped == mismatches.assets_without_identities`.

## Proximos passos recomendados (Sprint seguinte)

1. Persistir `stage_stats` em tabela de execucao de job (`xdr_sync_run`) por `tenant+job+stage`.
2. Adicionar testes automatizados de contrato OpenAPI x payload real em CI.
3. Padronizar paginacao e schema de resposta nas rotas remanescentes.
4. Entregar status operacional em UI para sync/coleta.
