# Status Fase 4-A + Plano Fase 4-B

---

## ESTADO ATUAL — O QUE TEMOS

A Fase 4-A entregou a fundação completa:

- **Fernet funcionando** — encrypt/decrypt com `is_fernet_token()` helper (detecta texto plano vs ciphertext, necessário para a migration)
- **APScheduler wired** no lifespan do FastAPI — 3 ticks com sessão isolada + `max_instances=1`
- **arq worker** com pool de DB próprio no startup/shutdown — processo separado correto
- **Migration Alembic** que encripta credenciais existentes e adiciona os campos novos
- **API de scans** com `arq_job_id` tracking
- **Credenciais nunca expõem senha** pela API
- **docker-compose** com serviço `arq-worker`

O que os testes de import confirmam: **a estrutura está correta**. O que eles não confirmam: se o sistema funciona com dados reais fluindo.

---

## GATE OBRIGATÓRIO — Validação Runtime da 4-A

Estes 5 itens precisam ser executados e confirmados **antes de iniciar a 4-B**. A 4-B vai depender diretamente de tudo isso funcionando.

### Passo 1 — Aplicar a migration

```bash
cd backend
alembic upgrade head
```

**O que verificar depois:**
```sql
-- Confirmar que os novos campos existem
\d xdr_scan_job        -- deve ter: config, target_value, hosts_success, arq_job_id
\d xdr_scan_result     -- deve ter: asset_id, protocol_used, raw_data, error_message
\d xdr_event           -- deve ter: asset_id, identity_id, raw_data
\d xdr_credential      -- coluna deve se chamar: password_encrypted (não password)

-- Confirmar que as 3 credenciais de teste estão encriptadas
SELECT id, label, password_encrypted FROM xdr_credential;
-- O valor deve começar com 'gAAAAA' (prefixo Fernet base64)
```

### Passo 2 — Testar credencial (encriptação em repouso)

```bash
curl -X POST http://localhost:8080/api/v1/credentials \
  -H "Content-Type: application/json" \
  -d '{"label":"test-snmp","credential_type":"snmp_v2","community":"public"}'
```

**O que verificar:**
- Resposta JSON não tem campo `password` nem `password_encrypted`
- No banco: `SELECT password_encrypted FROM xdr_credential WHERE label='test-snmp'` → começa com `gAAAAA`

### Passo 3 — Testar scan job (arq enqueue + tracking)

```bash
# Com arq worker rodando em outro terminal:
arq app.workers.arq_worker.WorkerSettings

# Criar scan job:
curl -X POST http://localhost:8080/api/v1/scans \
  -H "Content-Type: application/json" \
  -d '{"target":"10.72.30.0/24","target_type":"subnet","profile":"quick"}'
```

**O que verificar:**
- Resposta tem `arq_job_id` preenchido (não null)
- Log do arq worker mostra: `[placeholder] scan_job <id> recebido`
- `GET /api/v1/scans` lista o job com status

### Passo 4 — Verificar APScheduler nos logs

```bash
docker-compose up backend
# Aguardar 60s e observar logs
```

**O que verificar nos logs:**
```
INFO: Scheduler started
INFO: correlation_tick started
INFO: correlation_tick completed in Xs
INFO: alert_tick started
INFO: alert_tick completed in Xs
# A cada 60s, sem sobreposição, sem erros
```

### Passo 5 — Verificar arq worker conecta no Redis

```bash
docker-compose up arq-worker
```

**O que verificar:**
```
INFO: Starting arq worker v0.x
INFO: arq worker: DB pool initialized
INFO: Listening on redis://...
# Sem erros de conexão com Redis nem com o banco
```

**Só depois desses 5 passos confirmados, iniciar a Fase 4-B.**

---

## FASE 4-B — GLPI CONNECTOR

Com a fundação validada, a 4-B pode começar. O objetivo é ter **dados reais fluindo para o banco pela primeira vez**.

### O que será construído

```
app/
  connectors/
    glpi_mysql.py      → bulk sync via aiomysql (computers, users, entities, tickets)
    glpi_api.py        → session management + operações de ticket
    glpi_schemas.py    → Pydantic models para dados GLPI
  workers/
    arq_worker.py      → substituir placeholder run_glpi_sync() pela implementação real
```

### Decisões que precisam ser tomadas ANTES do prompt de implementação

**Decisão 1 — Dual-tenant (DTIC + SIS): sync unificado ou separado?**

Você tem duas instâncias GLPI com bases MySQL diferentes (`glpi2db` para DTIC, `sisdb` para SIS). Há duas abordagens:

- **Opção A (Separado):** Dois workers distintos — `run_glpi_dtic_sync()` e `run_glpi_sis_sync()`. Mais isolamento, mais fácil de debugar, mas duplica código.
- **Opção B (Unificado com tenant):** Um único `run_glpi_sync(ctx, tenant: str)` que recebe "dtic" ou "sis" e carrega a config correspondente do `.env`. Mais limpo, mais extensível.

**Recomendação: Opção B** — um connector, dois tenants. O `xdr_entity` e `xdr_asset` já devem ter um campo `tenant` ou `source` para distinguir a origem.

**Decisão 2 — Frequência do sync MySQL**

- Bulk sync completo: a cada 4h (recomendado para começar)
- Ticket sync via API: a cada 15min (tickets mudam mais rápido)

Isso pode ir como parâmetro no `arq_worker.py` via APScheduler:
```python
# No scheduler.py, adicionar após a Fase 4-A:
scheduler.add_job(enqueue_glpi_sync, IntervalTrigger(hours=4), id="glpi_sync", max_instances=1, coalesce=True)
scheduler.add_job(enqueue_ticket_sync, IntervalTrigger(minutes=15), id="ticket_sync", max_instances=1, coalesce=True)
```

**Decisão 3 — Chave de dedup (como identificar se um asset já existe)**

Ao fazer o sync, como o connector decide se cria um novo `xdr_asset` ou atualiza o existente?

- **Por `glpi_id`:** se `xdr_asset.glpi_id IS NOT NULL` e bate com o GLPI, atualiza. Mais confiável.
- **Por hostname:** se o hostname do GLPI bate com um asset descoberto pelo scan de rede, faz merge. Mais inteligente, mas mais arriscado (hostnames podem mudar ou colidir).

**Recomendação:** upsert por `glpi_id` como chave primária de dedup. Se o asset já veio do scan de rede (sem `glpi_id`), correlacionar por hostname num segundo passo — separar dedup de correlação.

### Campos novos necessários no schema atual

A migration da 4-B precisa adicionar:

```sql
-- xdr_asset
ALTER TABLE xdr_asset ADD COLUMN glpi_id INTEGER;
ALTER TABLE xdr_asset ADD COLUMN glpi_status VARCHAR(64);   -- "En uso", "En mantenimiento"
ALTER TABLE xdr_asset ADD COLUMN source VARCHAR(32);         -- "scan", "glpi_dtic", "glpi_sis"
ALTER TABLE xdr_asset ADD COLUMN serial_number VARCHAR(128);
ALTER TABLE xdr_asset ADD COLUMN asset_tag VARCHAR(64);
ALTER TABLE xdr_asset ADD COLUMN last_glpi_sync TIMESTAMPTZ;

-- xdr_entity (atualmente vazia — precisará ser populada primeiro)
ALTER TABLE xdr_entity ADD COLUMN glpi_id INTEGER;
ALTER TABLE xdr_entity ADD COLUMN tenant VARCHAR(16);        -- "dtic" | "sis"

-- xdr_ticket (atualmente vazia)
ALTER TABLE xdr_ticket ADD COLUMN glpi_id INTEGER;
ALTER TABLE xdr_ticket ADD COLUMN tenant VARCHAR(16);
ALTER TABLE xdr_ticket ADD COLUMN requester_identity_id UUID; -- FK para xdr_identity
```

### Ordem de sync (importante — dependências entre tabelas)

O sync não pode acontecer em qualquer ordem porque há FKs:

```
1. xdr_entity     ← glpi_entities (sem dependências)
2. xdr_identity   ← glpi_users (depende de entity para department)
3. xdr_group      ← glpi_groups (depende de entity)
4. xdr_asset      ← glpi_computers (depende de entity, identity)
5. xdr_asset_interface  ← glpi_networkports (depende de asset)
6. xdr_asset_interface_ip ← glpi_ipaddresses (depende de interface)
7. xdr_ticket     ← glpi_tickets (depende de asset, identity)
```

O connector precisa respeitar essa ordem para não violar constraints de FK.

### Verificação de sucesso da Fase 4-B

Ao final, executar:
```sql
-- Deve ter dados reais
SELECT COUNT(*) FROM xdr_entity;    -- > 0 (entidades GLPI)
SELECT COUNT(*) FROM xdr_asset;     -- > 1 (mais que o asset de teste)
SELECT COUNT(*) FROM xdr_identity;  -- > 0 (usuários GLPI)
SELECT COUNT(*) FROM xdr_ticket;    -- > 0 (tickets)

-- Verificar que glpi_id está preenchido
SELECT id, hostname, glpi_id, source FROM xdr_asset WHERE glpi_id IS NOT NULL LIMIT 5;
```

---

## VISÃO DO ESTADO APÓS 4-B

```
xdr_entity     → ✅ populada (entidades GLPI DTIC + SIS)
xdr_asset      → ✅ populada (computadores do GLPI + 1 do scan)
xdr_identity   → ✅ populada (usuários GLPI)
xdr_group      → ✅ populada (grupos GLPI)
xdr_ticket     → ✅ populada (tickets abertos)
xdr_correlation → ❌ ainda vazia (vem na 4-C com AD)
xdr_event      → ❌ ainda vazia (vem na 4-C com Syslog)
xdr_alert      → ❌ ainda vazia (sem events, sem disparos)
xdr_scan_job   → ✅ tem jobs registrados (da API)
xdr_credential → ✅ encriptada
```

O **CommandCenter** vai começar a mostrar dados reais de assets e identidades. A página de **Correlation** ainda vai mostrar 0 (sem AD ainda). A página de **Alerts** ainda vazia.

---

## RESUMO — SEQUÊNCIA DE AÇÃO

```
AGORA:
  1. alembic upgrade head
  2. Testar credencial (ciphertext no banco)
  3. Testar POST /scans (arq_job_id salvo)
  4. Confirmar APScheduler nos logs (ticks de 60s)
  5. Confirmar arq worker conecta no Redis

DEPOIS (Fase 4-B):
  6. Definir: sync unificado dual-tenant (recomendado) ou separado?
  7. Criar migration com campos novos (glpi_id, source, tenant, serial_number)
  8. Implementar glpi_mysql.py (aiomysql bulk sync respeitando ordem de FK)
  9. Implementar glpi_api.py (ticket sync via REST)
  10. Substituir placeholder run_glpi_sync() no arq_worker.py
  11. Primeiro sync → validar dados nas 7 tabelas
```
