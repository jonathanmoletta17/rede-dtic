# XDR Platform — Revisão Técnica Profunda
## Stack, Alternativas, GLPI e Active Directory

> Baseado no relatório de análise de 12/03/2026 (Antigravity)

---

## 1. DIAGNÓSTICO GERAL

O relatório do Antigravity revelou um projeto com **frontend e backend API sólidos, mas sem pipeline de dados funcional**. Das 18 tabelas, 16 estão vazias. Toda a camada de coleta (~1.500 linhas de legado) não foi portada.

O trabalho agora é construir essa pipeline com qualidade e robustez — não apenas portar o legado, mas revisar cada decisão tecnológica antes de reimplementar.

---

## 2. CAMADA DE WORKERS / SCHEDULER

### Estado atual (legado + XDR novo)
O legado usava um **loop `while True` em processo separado** (`scan_worker.py`, `worker.py`). O XDR novo não tem nenhum worker. O plano de ação sugere um `background.py` async no lifespan do FastAPI.

### Problema com a abordagem de loop no lifespan
- Se o FastAPI cair, o worker some junto
- Sem retry automático em caso de falha de tarefa
- Sem visibilidade do estado de execução
- Sem distribuição entre múltiplos processos

### Alternativas avaliadas

| Opção | Prós | Contras | Veredito |
|---|---|---|---|
| `asyncio` loop no lifespan | Zero dependências | Sem retry, sem visibilidade, frágil | ❌ Não usar |
| **APScheduler 3.x** | Leve, integra nativamente com FastAPI, suporta cron + interval | Sem persistência de jobs entre restarts | ✅ Melhor para scheduled tasks simples |
| **arq** (Async Redis Queue) | Retry automático, job tracking, async nativo, usa Redis já existente | Requer worker process separado | ✅ Melhor para tasks pesadas (scan) |
| Celery + Redis | Produção, Flower UI, muito maduro | Complexo demais para esse escalonamento | ⚠️ Overkill para agora |
| RQ (Redis Queue) | Simples, visível | Não é async | ❌ Não combina com FastAPI async |

### Recomendação: arquitetura híbrida

```
FastAPI (API + lifespan)
  └─ APScheduler                    → tasks periódicas leves
       ├─ a cada 60s: CorrelationService.run_exact_match()
       ├─ a cada 60s: AlertService.run_rules()
       └─ a cada 1h:  RetentionService.prune()

arq Worker (processo separado)       → tasks pesadas de scan
  ├─ ScanJob: run_scan(job_id)       → pode demorar minutos
  ├─ NetworkMonitor: ARP discovery   → loop contínuo
  └─ GLPISync: pull_and_upsert()    → bulk sync periódico
```

**Por que APScheduler para correlação/alertas e arq para scan?**
Correlação e alertas são operações rápidas (~segundos) que devem rodar em ciclo fixo — APScheduler dentro do FastAPI é perfeito. Scan de rede pode demorar vários minutos por subnet — arq garante que o job não bloqueie a API, tem retry em falha, e pode ser monitorado.

```python
# Instalação
pip install apscheduler arq cryptography ldap3 aiomysql
```

---

## 3. SCAN ENGINE — BIBLIOTECAS

### 3.1 ARP/ICMP Discovery

**Legado usa:** `scapy`

| Lib | Velocidade | Root? | Async? | Veredito |
|---|---|---|---|---|
| **scapy** | Média | Sim (CAP_NET_RAW) | Não nativo | ✅ Manter — mais controle |
| python-nmap | Alta | Sim | Não | ⚠️ Wrapper nmap, depende de binário externo |
| dpkt | Alta | Sim | Não | ❌ Mais baixo nível, mais código |

**Decisão:** manter `scapy` para ARP. Para ICMP ping puro, usar `icmplib` (async, não precisa de root para ICMP echo em alguns sistemas). Para o TCP sweep assíncrono, usar `asyncio.open_connection()` diretamente — mais rápido que qualquer lib wrapper.

### 3.2 SNMP

**Legado usa:** `pysnmp`

| Lib | Velocidade | Async? | Veredito |
|---|---|---|---|
| **pysnmp** | Lenta (puro Python) | Sim (asyncio) | ⚠️ Funciona mas lento |
| **easysnmp** | ~10x mais rápida (C bindings via net-snmp) | Não | ✅ Preferível para volume |
| puresnmp | Média (puro Python) | Sim | ✅ Boa alternativa se net-snmp não disponível |

**Decisão:** usar `easysnmp` se `net-snmp` estiver disponível no container Docker. Se não, `puresnmp` como fallback. O ganho de velocidade é significativo para scans de /24 com muitos dispositivos SNMP.

```dockerfile
# Dockerfile
RUN apt-get install -y libsnmp-dev snmp-mibs-downloader
RUN pip install easysnmp
```

### 3.3 WMI (Windows Management Instrumentation)

**Legado usa:** `impacket` (DCOM/RPC)

Não existe alternativa real para WMI via DCOM em Python. `impacket` é o padrão de fato. Manter.

**Atenção:** WMI requer credenciais de domínio válidas — essas devem vir da tabela `xdr_credential` (com Fernet encrypt), não hardcoded.

### 3.4 Fingerprinting HTTP/DNS

**Legado:** DNS reverso + HTTP HEAD + port heuristics

Adicionar `httpx` (async, mais moderno que `aiohttp` para requests simples) para o HTTP fingerprint. Para DNS, usar `aiodns` (async puro).

---

## 4. SEGURANÇA DE CREDENCIAIS

### Problema identificado
Credentials armazenadas em texto plano no banco. Legado tinha `Fernet` (lib `cryptography`).

### Implementação recomendada

```python
# app/security.py
from cryptography.fernet import Fernet
import os

_key = os.environ["CREDENTIAL_ENCRYPTION_KEY"]  # 32-byte base64 key
_fernet = Fernet(_key.encode())

def encrypt(plaintext: str) -> str:
    return _fernet.encrypt(plaintext.encode()).decode()

def decrypt(ciphertext: str) -> str:
    return _fernet.decrypt(ciphertext.encode()).decode()
```

```bash
# Gerar a chave (uma vez, salvar no .env)
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

**Regra:** a chave Fernet nunca vai para o banco — só para variável de ambiente. O banco armazena apenas o ciphertext.

---

## 5. GLPI — ESTRATÉGIA DE INTEGRAÇÃO

Você tem **dois mecanismos de acesso ao GLPI** disponíveis:
- **API REST** (app_token + user_token por instância)
- **MySQL read-only direto** (duas bases: `glpi2db` para DTIC, `sisdb` para SIS)

Essas são abordagens com trade-offs distintos. A escolha certa é **usar ambas**, cada uma onde é superior.

### 5.1 Quando usar a API REST

**Use a API para:**
- Criar/atualizar tickets em tempo real
- Buscar um ativo específico por ID (asset detail 360°)
- Ações que precisam respeitar permissões do GLPI (audit trail)
- Webhooks (se o GLPI da instância suportar)

**Autenticação GLPI REST:**
```python
# Fluxo correto: init_session → operações → kill_session
import httpx

async def glpi_session(base_url: str, app_token: str, user_token: str):
    async with httpx.AsyncClient() as client:
        # Iniciar sessão
        r = await client.get(
            f"{base_url}/initSession",
            headers={
                "App-Token": app_token,
                "Authorization": f"user_token {user_token}",
            }
        )
        session_token = r.json()["session_token"]
        
        # Operações com o session_token
        headers = {"App-Token": app_token, "Session-Token": session_token}
        assets = await client.get(f"{base_url}/Computer", headers=headers)
        
        # Encerrar sessão (importante — GLPI tem limite de sessões)
        await client.get(f"{base_url}/killSession", headers=headers)
        
        return assets.json()
```

**Endpoints GLPI REST mais relevantes:**
```
GET /Computer              → lista computadores (paginação via range)
GET /Computer/{id}         → detalhe com sub-fields
GET /User                  → usuários
GET /Ticket                → tickets (filtrar por status, entidade)
GET /NetworkEquipment      → switches, roteadores
GET /Printer               → impressoras
GET /Monitor               → monitores (associados a computadores)
GET /Computer/{id}/Computer_Item → periféricos vinculados
```

**Paginação:** o GLPI usa header `Range: 0-49` (não query params). Para bulk, iterar em chunks de 50.

### 5.2 Quando usar o banco MySQL direto

**Use o MySQL para:**
- Sync inicial completo (milhares de registros)
- Queries complexas com joins entre entidades GLPI
- Dados históricos de logs e movimentações
- Campos internos não expostos pela API (ex: `glpi_computers_pulse`, campos customizados)

**Stack recomendada para MySQL async:**
```python
# aiomysql para queries async
import aiomysql

async def get_glpi_assets(db_config: dict) -> list[dict]:
    conn = await aiomysql.connect(**db_config)
    async with conn.cursor(aiomysql.DictCursor) as cur:
        await cur.execute("""
            SELECT 
                c.id AS glpi_id,
                c.name AS hostname,
                c.serial,
                c.otherserial AS asset_tag,
                c.comment,
                ci.ip_addresses,
                u.name AS last_user,
                s.name AS status,
                os.name AS os_name,
                m.name AS manufacturer,
                ct.name AS device_type,
                e.completename AS entity
            FROM glpi_computers c
            LEFT JOIN glpi_computertypes ct ON ct.id = c.computertypes_id
            LEFT JOIN glpi_manufacturers m ON m.id = c.manufacturers_id
            LEFT JOIN glpi_states s ON s.id = c.states_id
            LEFT JOIN glpi_operatingsystems os ON os.id = c.operatingsystems_id
            LEFT JOIN glpi_users u ON u.id = c.users_id
            LEFT JOIN glpi_entities e ON e.id = c.entities_id
            WHERE c.is_deleted = 0 AND c.is_template = 0
        """)
        return await cur.fetchall()
```

**Tabelas GLPI mais relevantes no MySQL:**
```
glpi_computers              → ativos principais
glpi_computertypes          → tipo (workstation, server, laptop)
glpi_manufacturers          → fabricantes
glpi_states                 → status (em uso, em manutenção, etc.)
glpi_operatingsystems       → OS
glpi_users                  → usuários
glpi_groups                 → grupos/departamentos
glpi_entities               → entidades organizacionais (DTIC, SIS, etc.)
glpi_networkports           → interfaces de rede (IP, MAC)
glpi_networknames           → nomes DNS associados
glpi_ipaddresses            → IPs
glpi_tickets                → chamados
glpi_items_tickets          → relação chamado ↔ ativo
glpi_computers_items        → periféricos (monitor, printer) vinculados
glpi_plugin_*               → dados de plugins (FusionInventory, etc.)
```

### 5.3 Estratégia híbrida recomendada (GLPI)

```
GLPISync Service
├─ Bulk Sync (a cada 4h) → MySQL read-only direto
│   ├─ Pull todos os computers, users, entities, groups
│   ├─ Upsert em xdr_entity, xdr_asset (glpi_id como chave)
│   └─ Log de sincronização em xdr_event
│
├─ Ticket Sync (a cada 15min) → API REST
│   ├─ GET /Ticket?range=0-49&sort=date_mod&order=DESC
│   └─ Upsert em xdr_ticket
│
└─ Asset Detail (sob demanda) → API REST
    └─ GET /Computer/{glpi_id} → enriquecer xdr_asset com dados extras
```

### 5.4 Mapeamento de campos GLPI → XDR

| Campo GLPI (MySQL) | Campo XDR | Tabela XDR |
|---|---|---|
| `glpi_computers.id` | `glpi_id` | `xdr_asset` |
| `glpi_computers.name` | `hostname` | `xdr_asset` |
| `glpi_computers.serial` | `serial_number` | `xdr_asset` |
| `glpi_computertypes.name` | `device_type` | `xdr_asset` |
| `glpi_manufacturers.name` | `manufacturer` | `xdr_asset` |
| `glpi_states.name` | `glpi_status` | `xdr_asset` |
| `glpi_operatingsystems.name` | `os_name` | `xdr_asset` |
| `glpi_users.name` | `glpi_user` | `xdr_asset` |
| `glpi_entities.completename` | `name` | `xdr_entity` |
| `glpi_networkports.mac` | `mac_address` | `xdr_asset_interface` |
| `glpi_ipaddresses.name` | `ip_address` | `xdr_asset_interface_ip` |
| `glpi_tickets.id` | `glpi_id` | `xdr_ticket` |
| `glpi_tickets.name` | `title` | `xdr_ticket` |
| `glpi_tickets.content` | `description` | `xdr_ticket` |
| `glpi_tickets.status` | `status` | `xdr_ticket` |
| `glpi_tickets.urgency` | `priority` | `xdr_ticket` |

---

## 6. ACTIVE DIRECTORY — ESTRATÉGIA DE INTEGRAÇÃO

### O legado não tinha connector LDAP — dados vinham via Syslog

Essa é uma decisão arquitetural importante a tomar agora. Há duas abordagens fundamentalmente diferentes:

### Opção A: LDAP direto (pull)

**Lib recomendada: `ldap3`** (puro Python, async-friendly, suporta AD completamente)

```python
from ldap3 import Server, Connection, ALL, NTLM, SUBTREE

# Conexão com AD
server = Server("dc.ppiratini.intra.rs.gov.br", get_info=ALL, use_ssl=True)
conn = Connection(
    server,
    user="DOMAIN\\service_account",
    password="...",
    authentication=NTLM,
    auto_bind=True
)

# Buscar todos os usuários ativos
conn.search(
    search_base="DC=ppiratini,DC=intra,DC=rs,DC=gov,DC=br",
    search_filter="(&(objectClass=user)(objectCategory=person)(!(userAccountControl:1.2.840.113556.1.4.803:=2)))",
    search_scope=SUBTREE,
    attributes=[
        "sAMAccountName", "displayName", "mail", "department",
        "title", "manager", "memberOf", "lastLogon",
        "userAccountControl", "whenCreated", "distinguishedName"
    ]
)

# Buscar computadores do domínio
conn.search(
    search_base="DC=ppiratini,DC=intra,DC=rs,DC=gov,DC=br",
    search_filter="(objectClass=computer)",
    attributes=["name", "dNSHostName", "operatingSystem", "lastLogonTimestamp", "distinguishedName"]
)
```

**Delta sync (eficiente — só busca mudanças desde último sync):**
```python
# Usar uSNChanged para delta sync
last_usn = load_last_usn()  # salvar em xdr_event ou config table

conn.search(
    search_filter=f"(&(objectClass=user)(uSNChanged>={last_usn}))",
    attributes=["sAMAccountName", "uSNChanged", ...]
)

save_last_usn(max(obj["uSNChanged"] for obj in conn.entries))
```

### Opção B: Syslog / Eventos de segurança (push)

Consiste em receber eventos de segurança do Windows via Syslog (ou WinRM Event Log) e parseá-los para popular `xdr_event`, `xdr_observed_session`, e disparar regras de alerta.

**Eventos relevantes do Windows Event Log:**

| Event ID | Significado | Tabela XDR |
|---|---|---|
| 4624 | Logon bem-sucedido | `xdr_observed_session`, `xdr_event` |
| 4625 | Falha de logon | `xdr_event` → dispara `_rule_failed_logon_spike` |
| 4740 | Conta bloqueada (lockout) | `xdr_alert` → dispara `_rule_account_lockout` |
| 4767 | Conta desbloqueada | `xdr_event` |
| 4648 | Logon com credenciais explícitas | `xdr_event` |
| 4720 | Nova conta criada | `xdr_identity` + `xdr_event` |
| 4726 | Conta deletada | `xdr_identity` (soft delete) |
| 4728/4732 | Membro adicionado a grupo | `xdr_event` |

**Stack para receber Syslog:**
```python
# syslogd simples com asyncio
import asyncio, re

class SyslogProtocol(asyncio.DatagramProtocol):
    def datagram_received(self, data: bytes, addr):
        message = data.decode(errors="replace")
        event = parse_windows_event(message)
        if event:
            asyncio.create_task(process_event(event))

# Servir na porta 514 (UDP) ou 6514 (TLS)
loop.run_until_complete(
    loop.create_datagram_endpoint(SyslogProtocol, local_addr=("0.0.0.0", 514))
)
```

### Recomendação: abordagem híbrida (A + B)

```
AD Integration
├─ ldap3 (pull periódico a cada 2h)
│   ├─ Full sync inicial: todos users + computers → xdr_identity, xdr_group
│   ├─ Delta sync (uSNChanged): só mudanças → eficiente
│   └─ Correlação hostname AD ↔ xdr_asset via dNSHostName
│
└─ Syslog listener (push contínuo)
    ├─ Logons (4624) → xdr_observed_session (quem usou qual máquina)
    ├─ Falhas (4625) → xdr_event (matéria-prima para alertas)
    └─ Lockouts (4740) → xdr_alert direto (crítico, alertar imediato)
```

**Por que híbrido?**
- LDAP pull → inventário de identidades, grupos, OUs
- Syslog → comportamento em tempo real (quem logou onde, quando)
- Combinados: você sabe QUEM existe (LDAP) E O QUE faz (Syslog)

---

## 7. CORRELAÇÃO ASSET ↔ IDENTITY

Com as duas fontes (Network Scan + GLPI + AD), a correlação precisa de uma **ordem de precedência** clara:

```
Para vincular xdr_asset a xdr_identity:

1. Hostname exato (case-insensitive)
   asset.hostname == identity.sam_account_name (AD computer)
   
2. IP + hostname (via xdr_observed_session)
   último logon na IP do asset → identity que fez o logon
   
3. glpi_user (GLPI last_user)
   asset.glpi_user == identity.sam_account_name
   
4. DNS reverse lookup
   IP do asset → hostname → match com identity
```

Cada correlação deve ser registrada com `match_method` e `confidence_score`:
```python
# xdr_correlation deve ter
{
    "asset_id": uuid,
    "identity_id": uuid,
    "match_method": "hostname_exact" | "last_logon" | "glpi_user" | "dns",
    "confidence": 1.0 | 0.9 | 0.7 | 0.5,
    "last_seen": datetime,
}
```

---

## 8. BANCO DE DADOS — ÍNDICES E PERFORMANCE

### Índices críticos que precisam ser criados

```sql
-- xdr_event (tabela de maior volume — será particionada)
CREATE INDEX idx_event_created_at ON xdr_event (created_at DESC);
CREATE INDEX idx_event_asset_time ON xdr_event (asset_id, created_at DESC);
CREATE INDEX idx_event_identity_time ON xdr_event (identity_id, created_at DESC);
CREATE INDEX idx_event_type_time ON xdr_event (event_type, created_at DESC);

-- xdr_alert
CREATE INDEX idx_alert_created ON xdr_alert (created_at DESC);
CREATE INDEX idx_alert_severity ON xdr_alert (severity, is_resolved, created_at DESC);
CREATE INDEX idx_alert_asset ON xdr_alert (asset_id, created_at DESC);

-- xdr_asset
CREATE INDEX idx_asset_hostname ON xdr_asset (hostname);
CREATE INDEX idx_asset_online ON xdr_asset (is_online, last_seen DESC);
CREATE INDEX idx_asset_type ON xdr_asset (device_type);

-- xdr_observed_session
CREATE INDEX idx_session_identity ON xdr_observed_session (identity_id, started_at DESC);
CREATE INDEX idx_session_asset ON xdr_observed_session (asset_id, started_at DESC);

-- xdr_asset_interface_ip
CREATE INDEX idx_ip_address ON xdr_asset_interface_ip (ip_address);
```

### Particionamento da tabela xdr_event

Quando a ingestão começar, `xdr_event` vai crescer rapidamente. Particionar por mês:

```sql
-- Recriar como tabela particionada (antes de ter dados)
CREATE TABLE xdr_event (
    id UUID DEFAULT gen_random_uuid(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    event_type VARCHAR(64),
    asset_id UUID,
    identity_id UUID,
    raw_data JSONB,
    ...
) PARTITION BY RANGE (created_at);

-- Criar partições mensais
CREATE TABLE xdr_event_2026_03 PARTITION OF xdr_event
    FOR VALUES FROM ('2026-03-01') TO ('2026-04-01');
CREATE TABLE xdr_event_2026_04 PARTITION OF xdr_event
    FOR VALUES FROM ('2026-04-01') TO ('2026-05-01');
-- Automatizar criação com pg_partman extension
```

---

## 9. FRONTEND — DADOS EM TEMPO REAL

### Para alertas e status de scan: SSE (Server-Sent Events)

WebSocket é bidirecional — desnecessário aqui (o dado flui só do servidor para o cliente). SSE é mais simples, nativo do browser, e FastAPI suporta nativamente:

```python
# FastAPI SSE endpoint
from fastapi.responses import StreamingResponse
import asyncio, json

@router.get("/api/v1/stream/alerts")
async def stream_alerts():
    async def event_generator():
        while True:
            alerts = await get_recent_alerts(limit=10)
            yield f"data: {json.dumps(alerts)}\n\n"
            await asyncio.sleep(5)
    
    return StreamingResponse(event_generator(), media_type="text/event-stream")
```

```typescript
// React frontend
const es = new EventSource("/api/v1/stream/alerts");
es.onmessage = (e) => setAlerts(JSON.parse(e.data));
```

### Para status de scan em andamento: polling simples

O scan pode demorar minutos. Um polling de 3s no `GET /api/v1/scans/{id}` é suficiente — não precisa de WebSocket ou SSE para isso.

---

## 10. ARQUITETURA FINAL RECOMENDADA

```
┌─────────────────────────────────────────────────────┐
│  FONTES EXTERNAS                                    │
│  Network (scapy/asyncio) │ GLPI MySQL │ AD ldap3   │
│  GLPI API REST           │           │ AD Syslog   │
└────────────┬─────────────┴─────┬─────┴──────┬──────┘
             │                   │            │
┌────────────▼───────────────────▼────────────▼──────┐
│  WORKERS (arq + APScheduler)                        │
│  arq: ScanWorker │ GLPISync │ LDAPSync              │
│  APScheduler: Correlation (60s) │ Alerts (60s)      │
│               Retention (1h)                        │
└─────────────────────────┬──────────────────────────┘
                          │
┌─────────────────────────▼──────────────────────────┐
│  PROCESSING                                         │
│  Normalização │ OUI Lookup │ Fingerprinting         │
│  Correlação   │ Alert Rules │ Dedup (upsert)        │
└─────────────────────────┬──────────────────────────┘
                          │
┌─────────────────────────▼──────────────────────────┐
│  PostgreSQL 15 (18 tabelas)                         │
│  xdr_event particionado por mês                     │
│  Índices compostos por asset/identity/time          │
│  Credentials encriptadas (Fernet)                   │
└─────────────────────────┬──────────────────────────┘
                          │
┌─────────────────────────▼──────────────────────────┐
│  FastAPI (22+ endpoints) + Redis (arq queue)        │
│  SSE /stream/alerts │ JWT auth │ Paginação cursor   │
└─────────────────────────┬──────────────────────────┘
                          │
┌─────────────────────────▼──────────────────────────┐
│  React 19 + TailwindCSS 4                           │
│  CommandCenter │ Assets │ Identities │ Alerts       │
│  Correlation   │ Creds  │ Search     │ Scan Control │
└────────────────────────────────────────────────────┘
```

---

## 11. PLANO DE IMPLEMENTAÇÃO REVISADO

### Fase 4-A: Fundação da Pipeline (1 semana)
1. `pip install arq apscheduler ldap3 aiomysql easysnmp cryptography httpx`
2. Portar `security.py` (Fernet) → encriptar credenciais existentes no banco
3. Criar `app/workers/scheduler.py` (APScheduler) → wire Correlation + Alerts + Retention
4. Criar `app/workers/arq_worker.py` → definir jobs: `scan_job`, `glpi_sync`, `ldap_sync`
5. Wire arq worker no `docker-compose.yml` como serviço separado

### Fase 4-B: GLPI Connector (1 semana)
6. `app/connectors/glpi_mysql.py` → bulk sync via aiomysql (computers, users, entities, tickets)
7. `app/connectors/glpi_api.py` → session management + ticket operations
8. Criar migrations para campos: `xdr_asset.glpi_id`, `xdr_entity.glpi_id`, etc.
9. Primeiro sync completo → validar dados nas tabelas

### Fase 4-C: AD/LDAP Connector (1 semana)
10. `app/connectors/ldap_connector.py` → full sync + delta sync (uSNChanged)
11. `app/workers/syslog_listener.py` → UDP 514, parsear Event IDs críticos
12. Trigger automático de AlertService quando Event ID 4740 chega
13. Correlação hostname AD ↔ xdr_asset

### Fase 4-D: Scan Engine (2 semanas)
14. Portar `app/scanners/` (socket, snmp com easysnmp, wmi)
15. Portar `app/scanners/fingerprinting.py` (OUI + port heuristics + HTTP title)
16. Portar `app/engine/scan_engine.py` (run_scan, process_scan_results)
17. Adicionar endpoint de controle de scan no frontend (nova página)

### Fase 4-E: Qualidade e Performance (1 semana)
18. Criar índices e particionamento da `xdr_event`
19. Implementar SSE para alertas no frontend
20. Cache de dashboard KPIs (Redis, TTL 30s)
21. Substituir paginação offset → cursor-based nas rotas de alto volume

---

## DEPENDÊNCIAS PYTHON FINAIS

```toml
# pyproject.toml / requirements.txt
fastapi>=0.115
sqlalchemy>=2.0
alembic
asyncpg          # driver PostgreSQL async (substituir psycopg2)
redis
arq              # async job queue
apscheduler>=3.10
ldap3            # Active Directory
aiomysql         # MySQL async (GLPI direct DB)
httpx            # HTTP async (GLPI API, fingerprinting)
cryptography     # Fernet para credenciais
easysnmp         # SNMP rápido (requer net-snmp no sistema)
# ou: puresnmp   # alternativa puro Python
scapy            # ARP discovery
impacket         # WMI/DCOM
aiodns           # DNS async
icmplib          # ICMP async
```
