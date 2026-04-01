# Revisão Crítica — Fase 4-A: Fundação da Pipeline

> Análise do plano entregue pelo Antigravity vs. o que é necessário para construção correta

**Veredito geral:** O plano tem a estrutura certa e as decisões arquiteturais corretas. Mas existem **8 gaps críticos** que, se não forem corrigidos antes de codar, vão gerar bugs silenciosos, vazamentos de memória ou falhas de segurança em produção. Nenhum deles é difícil de corrigir — mas todos precisam ser explicitados no prompt de implementação.

---

## ✅ O QUE ESTÁ CORRETO

- Escolha de `arq` para jobs pesados e `APScheduler` para ticks periódicos — decisão certa pelos motivos certos
- Fernet com chave via env var — correto
- `CREDENTIAL_ENCRYPTION_KEY` separada das outras configs — correto
- arq usando o Redis já existente — sem nova infraestrutura
- Placeholder jobs no arq — correto para esta fase
- `startup`/`shutdown` hooks no arq mencionados — necessários

---

## 🔴 GAPS CRÍTICOS

---

### Gap 1 — Sessão de Banco dentro do APScheduler (vai quebrar silenciosamente)

**O problema:**

O plano diz:
```
Job `correlation_tick` → CorrelationService.run_exact_match(db)
```

Mas não define **de onde vem o `db`**. Se a sessão SQLAlchemy for criada uma vez no startup e reutilizada nos ticks, isso é um **bug grave**: sessões SQLAlchemy não são thread-safe nem podem ser reutilizadas entre chamadas assíncronas distintas. A sessão vai ficar "stale" e eventualmente corromper dados ou travar.

**A solução correta — cada tick cria e fecha sua própria sessão:**

```python
# app/workers/scheduler.py
from app.database import AsyncSessionLocal  # sua factory de sessão

async def correlation_tick():
    async with AsyncSessionLocal() as db:
        try:
            svc = CorrelationService(db)
            await svc.run_exact_match()
            await db.commit()
        except Exception as e:
            await db.rollback()
            logger.error(f"correlation_tick failed: {e}")

async def alert_tick():
    async with AsyncSessionLocal() as db:
        try:
            svc = AlertService(db)
            await svc.run_rules()
            await db.commit()
        except Exception as e:
            await db.rollback()
            logger.error(f"alert_tick failed: {e}")

async def retention_tick():
    async with AsyncSessionLocal() as db:
        try:
            svc = RetentionService(db)
            await svc.prune()
            await db.commit()
        except Exception as e:
            await db.rollback()
            logger.error(f"retention_tick failed: {e}")
```

**Cada tick é uma unidade de trabalho independente com commit/rollback.**

---

### Gap 2 — Pool de conexão do arq Worker (processo separado não herda o pool do FastAPI)

**O problema:**

O arq roda como **processo separado** (`arq app.workers.arq_worker.WorkerSettings`). Isso significa que ele não tem acesso ao pool de conexão que o FastAPI inicializa. Se o `run_scan_job` tentar usar a DB sem criar seu próprio pool, vai falhar com erro de conexão.

**A solução — startup/shutdown hooks do arq devem inicializar o pool:**

```python
# app/workers/arq_worker.py
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from app.config import settings

async def startup(ctx: dict):
    """Chamado pelo arq quando o worker inicia."""
    engine = create_async_engine(settings.DATABASE_URL, pool_size=5, max_overflow=2)
    ctx["db_factory"] = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    ctx["engine"] = engine
    logger.info("arq worker: DB pool initialized")

async def shutdown(ctx: dict):
    """Chamado pelo arq quando o worker encerra."""
    await ctx["engine"].dispose()
    logger.info("arq worker: DB pool disposed")

async def run_scan_job(ctx: dict, scan_id: int):
    async with ctx["db_factory"]() as db:
        # lógica do scan aqui
        logger.info(f"[placeholder] scan_job {scan_id} recebido")
```

---

### Gap 3 — Migração das 3 credenciais existentes em texto plano

**O problema:**

O plano implementa Fernet para novas credenciais mas **não menciona migrar as 3 credenciais de teste já no banco**. Se o endpoint de detalhe/uso de credencial assumir que o campo está sempre encriptado, vai tentar decriptar texto plano e vai explodir com `InvalidToken` ou `binascii.Error`.

**A solução — migration Alembic com script de encriptação:**

```python
# migrations/versions/xxxx_encrypt_existing_credentials.py
from alembic import op
import sqlalchemy as sa
from cryptography.fernet import Fernet
import os

def upgrade():
    conn = op.get_bind()
    key = os.environ["CREDENTIAL_ENCRYPTION_KEY"]
    f = Fernet(key.encode())
    
    rows = conn.execute(sa.text(
        "SELECT id, password FROM xdr_credential WHERE password IS NOT NULL AND password != ''"
    )).fetchall()
    
    for row in rows:
        try:
            # Tentar decriptar — se falhar, é texto plano
            f.decrypt(row.password.encode())
            # Já encriptado, pular
        except Exception:
            # Texto plano — encriptar
            encrypted = f.encrypt(row.password.encode()).decode()
            conn.execute(sa.text(
                "UPDATE xdr_credential SET password = :pwd WHERE id = :id"
            ), {"pwd": encrypted, "id": row.id})
    
    op.alter_column("xdr_credential", "password",
        new_column_name="password_encrypted",
        existing_type=sa.String(512)
    )
```

**Renomear a coluna de `password` para `password_encrypted` é importante** — deixa explícito no schema que o campo é ciphertext, não plaintext.

---

### Gap 4 — Endpoint de credencial NUNCA deve retornar a senha decriptada na API

**O problema:**

O plano diz:
```
Decriptar senha ao listar/retornar credencial
```

Isso é um **risco de segurança sério**. Se a senha decriptada tiver disponível via API, qualquer token JWT comprometido expõe todas as credenciais SNMP/WMI/SSH.

**A regra correta:**

```python
# As senhas NUNCA saem pela API — nem encriptadas, nem decriptadas.
# O scanner acessa a DB diretamente via serviço interno.

# Schema de retorno da API (sem campo de senha):
class CredentialResponse(BaseModel):
    id: int
    label: str
    credential_type: str  # snmp_v2, wmi, ssh
    username: str | None
    domain: str | None
    # SEM campo password, SEM campo password_encrypted

# O ScanWorker (interno, não via API) usa:
async def get_credential_for_scan(db, credential_id: int) -> str:
    cred = await db.get(Credential, credential_id)
    return decrypt_password(cred.password_encrypted)  # só internamente
```

**Resumo:** senha entra (POST) → encripta → armazena. Nunca sai pela API. Só o worker interno lê e decripta para usar.

---

### Gap 5 — APScheduler dentro do FastAPI: job overlap (tick lento + tick rápido = colisão)

**O problema:**

Se o `correlation_tick` demorar mais de 60 segundos (ex: banco com muitos dados), o APScheduler vai disparar um **segundo tick enquanto o primeiro ainda está rodando**. Isso pode gerar condições de corrida e dados inconsistentes.

**A solução — `max_instances=1` e `misfire_grace_time`:**

```python
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

scheduler = AsyncIOScheduler()

scheduler.add_job(
    correlation_tick,
    trigger=IntervalTrigger(seconds=60),
    id="correlation_tick",
    max_instances=1,          # nunca roda 2 ao mesmo tempo
    misfire_grace_time=30,    # se atrasou até 30s, ainda executa; mais que isso, ignora
    coalesce=True,            # se perdeu vários ticks, roda só 1 ao recuperar
)
```

Aplicar `max_instances=1` e `coalesce=True` nos três jobs.

---

### Gap 6 — docker-compose.yml precisa de serviço arq separado (não mencionado)

**O problema:**

O plano menciona que o arq roda como processo separado, mas **não inclui a atualização do `docker-compose.yml`**. Sem isso, o worker nunca sobe em desenvolvimento nem em produção.

**O que adicionar:**

```yaml
# docker-compose.yml
services:
  backend:
    # ... configuração existente

  arq-worker:
    build:
      context: ./backend
    command: arq app.workers.arq_worker.WorkerSettings
    environment:
      - DATABASE_URL=${DATABASE_URL}
      - REDIS_URL=${REDIS_URL}
      - CREDENTIAL_ENCRYPTION_KEY=${CREDENTIAL_ENCRYPTION_KEY}
    depends_on:
      - postgres
      - redis
    restart: unless-stopped
    volumes:
      - ./backend:/app
```

**Um único arq worker para esta fase** — escalável para múltiplos workers depois se necessário.

---

### Gap 7 — `.env` precisa da nova variável (e como gerar a chave)

**O problema:**

`CREDENTIAL_ENCRYPTION_KEY` é nova e nenhum `.env.example` ou instrução de geração está documentada no plano. Qualquer desenvolvedor que clonar o repo vai ter startup failure.

**O que precisa ser adicionado ao `.env.example`:**

```dotenv
# === Security ===
# Gerar com: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
CREDENTIAL_ENCRYPTION_KEY=your-fernet-key-here

# === Redis ===
REDIS_URL=redis://localhost:6379
```

**E no README/setup:** documentar o comando de geração. A chave Fernet deve ser tratada como segredo de produção — nunca commitar no repo.

---

### Gap 8 — Plano de testes insuficiente (4 testes para 5 módulos novos)

**O problema:**

O plano lista 4 testes mas cria 5 novos módulos (`security.py`, `scheduler.py`, `arq_worker.py`, `scans.py`, model migrations). Os cenários de falha não estão cobertos.

**Testes que estão faltando:**

```python
# 1. Scheduler não deve crashar se um tick falhar
async def test_correlation_tick_db_error_is_swallowed():
    # DB indisponível → tick deve logar erro e continuar
    # Não deve derrubar o scheduler inteiro

# 2. Segundo tick não deve rodar se o primeiro ainda estiver ativo
async def test_scheduler_no_overlap():
    # max_instances=1 testado com mock de tick lento

# 3. Credencial com valor já encriptado não deve duplo-encriptar
async def test_encrypt_idempotent():
    # Fernet(Fernet(x)) != x — a migration deve detectar e pular

# 4. Endpoint POST /credentials não deve retornar o campo password
async def test_credential_response_no_password():
    response = client.post("/api/v1/credentials", json={...})
    assert "password" not in response.json()
    assert "password_encrypted" not in response.json()

# 5. arq worker startup deve criar pool de DB
async def test_arq_startup_creates_db_pool():
    ctx = {}
    await startup(ctx)
    assert "db_factory" in ctx
    assert "engine" in ctx
    await shutdown(ctx)
```

---

## 🟡 PONTOS DE ATENÇÃO (não são blockers, mas devem ser resolvidos)

### Atenção 1 — Driver de banco: asyncpg vs psycopg2

O plano não menciona o driver PostgreSQL. Se ainda estiver usando `psycopg2` (síncrono), os jobs async do APScheduler e do arq vão funcionar, mas de forma ineficiente — cada operação de banco bloqueia o event loop.

**Verificar se `DATABASE_URL` usa `postgresql+asyncpg://` e não `postgresql://`.**

```python
# config.py
DATABASE_URL: str = "postgresql+asyncpg://user:pass@localhost/xdr"
# NÃO: "postgresql://user:pass@localhost/xdr"  ← bloqueia o event loop
```

### Atenção 2 — Alembic migrations para os novos campos dos modelos

O plano menciona adicionar campos em `ScanJob`, `ScanResult` e `Event`, mas não inclui a geração das migrations correspondentes. Sem migration, os campos não existem no banco real.

```bash
# Após modificar os models, gerar:
alembic revision --autogenerate -m "fase4a_scan_and_event_fields"
alembic upgrade head
```

**Verificar que `alembic env.py` inclui todos os modelos** antes de rodar o autogenerate.

### Atenção 3 — `ScanJob.config` como JSONB precisa de typing correto

```python
# O plano propõe:
config = Column(JSONB)

# Precisa de typing pydantic no schema também:
class ScanJobCreate(BaseModel):
    target: str              # IP ou subnet ex: "10.72.30.0/24"
    target_type: str         # "ip" | "subnet" | "range"
    profile: str             # "quick" | "deep" | "wmi_only" | "snmp_only"
    credential_ids: list[int] = []
    config: dict = {}        # parâmetros extras (timeout, threads, etc.)
```

### Atenção 4 — arq: enfileirar scan job deve retornar o arq job_id

```python
# scans.py — POST /scans
@router.post("/scans")
async def create_scan(body: ScanJobCreate, db: AsyncSession = Depends(get_db)):
    # 1. Criar registro no banco (status=pending)
    scan_job = ScanJob(target=body.target, status="pending", ...)
    db.add(scan_job)
    await db.commit()
    
    # 2. Enfileirar no arq
    redis = await create_pool(RedisSettings.from_dsn(settings.REDIS_URL))
    arq_job = await redis.enqueue_job("run_scan_job", scan_job.id)
    
    # 3. Salvar o arq job_id para tracking
    scan_job.arq_job_id = arq_job.job_id
    await db.commit()
    
    return {"id": scan_job.id, "status": "pending", "arq_job_id": arq_job.job_id}
```

Sem o `arq_job_id`, o `GET /scans/{id}` não consegue consultar o status real do job no arq.

---

## CHECKLIST FINAL ANTES DE INICIAR A IMPLEMENTAÇÃO

Confirmar cada item antes de enviar o prompt de implementação ao Antigravity:

```
[ ] DATABASE_URL usa postgresql+asyncpg:// (não psycopg2)
[ ] AsyncSessionLocal factory está definida em app/database.py
[ ] Cada tick do APScheduler cria/fecha sua própria sessão
[ ] max_instances=1 e coalesce=True em todos os jobs do scheduler
[ ] arq startup hook inicializa pool de DB próprio
[ ] arq shutdown hook descarta o pool com engine.dispose()
[ ] Migration Alembic encripta as 3 credenciais existentes
[ ] Coluna renomeada de "password" para "password_encrypted"
[ ] Nenhum endpoint da API retorna campo de senha (encriptado ou não)
[ ] docker-compose.yml tem serviço arq-worker
[ ] .env.example tem CREDENTIAL_ENCRYPTION_KEY com instrução de geração
[ ] Alembic migration gerada para novos campos de ScanJob/ScanResult/Event
[ ] ScanJob.arq_job_id adicionado ao model para tracking
[ ] 5 testes adicionais cobrem cenários de falha e segurança
```

---

## PROMPT CORRIGIDO PARA O ANTIGRAVITY

Com os gaps identificados, o prompt de implementação deve incluir as seguintes instruções adicionais além do que já estava no plano original:

**Adicionar ao prompt:**

```
INSTRUÇÕES ADICIONAIS CRÍTICAS:

1. SESSÕES DE BANCO NOS TICKS:
   Cada job do APScheduler (correlation_tick, alert_tick, retention_tick) deve
   criar e fechar sua própria sessão usando `async with AsyncSessionLocal() as db`.
   Nunca reutilizar uma sessão entre ticks. Envolver em try/except com rollback.

2. POOL DE BANCO NO ARQ WORKER:
   Os hooks startup(ctx) e shutdown(ctx) do arq devem criar e descartar um
   create_async_engine com pool próprio. Guardar db_factory e engine no ctx dict.
   Cada job arq deve usar `async with ctx["db_factory"]() as db`.

3. MIGRATION DE CREDENCIAIS EXISTENTES:
   Criar migration Alembic que:
   (a) Detecta se o valor é texto plano ou já ciphertext Fernet
   (b) Encripta os que são texto plano
   (c) Renomeia a coluna de "password" para "password_encrypted"

4. API NUNCA RETORNA SENHA:
   O schema CredentialResponse não deve ter campo password nem password_encrypted.
   Decriptação só ocorre internamente no ScanWorker, nunca via endpoint HTTP.

5. SCHEDULER COM PROTEÇÃO DE OVERLAP:
   Todos os jobs do APScheduler devem ter max_instances=1 e coalesce=True.

6. DOCKER-COMPOSE:
   Adicionar serviço arq-worker com command: arq app.workers.arq_worker.WorkerSettings

7. ARQ JOB ID NO SCAN JOB:
   Adicionar campo arq_job_id (String, nullable) ao model ScanJob.
   O endpoint POST /scans deve salvar o job_id retornado pelo arq.enqueue_job().

8. .ENV.EXAMPLE:
   Adicionar CREDENTIAL_ENCRYPTION_KEY com comentário de como gerar:
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```
