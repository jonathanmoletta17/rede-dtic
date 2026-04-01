# Sessão de Análise Profunda — XDR Platform
## Roteiro para o Antigravity AI

---

## CONTEXTO GERAL

Concluímos as Fases 1, 2 e 3 da reconstrução da **XDR Platform**:

- **Fase 1**: Foundation — Docker Compose (PG 15 + Redis 7), FastAPI async, SQLAlchemy 2.0, Alembic, 11 tabelas
- **Fase 2**: Backend Merge — +7 tabelas (total 18), 5 services async, 22 endpoints testados
- **Fase 3**: Frontend Rebuild — React 19 + TailwindCSS 4 + react-router-dom 7, 8 páginas conectadas via proxy Vite

O app novo está estruturalmente pronto. **Agora precisamos garantir que:**
1. Nenhum valor dos projetos legados foi perdido
2. A pipeline completa de ingestão de dados (Rede → GLPI → AD → BD → Frontend) está corretamente definida e implementada

---

## BLOCO 1 — REVISÃO DOS PROJETOS LEGADOS

### Objetivo
Fazer uma varredura completa nos projetos legados e fragmentos de sessões anteriores, identificando tudo que tem valor e ainda **não foi portado** para o app novo.

### O que revisar

Percorra todos os artefatos disponíveis nas seguintes categorias:

#### 1.1 Lógica de negócio não portada
- Regras de correlação entre ativos, identidades e alertas que existiam nos scripts legados
- Algoritmos de scoring de risco de assets
- Lógica de detecção de orphans (ativos sem identidade vinculada)
- Regras de retenção de eventos e expiração de dados
- Qualquer heurística de agrupamento ou classificação de ativos por subnet, tipo, fabricante

#### 1.2 Queries e lógica de banco não migradas
- Queries SQL complexas que existiam nos legados (joins, CTEs, window functions)
- Views ou procedures que capturavam lógica importante
- Índices ou otimizações específicas que foram pensadas para os dados de rede
- Estratégias de particionamento de tabelas de eventos/logs

#### 1.3 Integrações parcialmente implementadas
- Código de consumo da API do GLPI (endpoints usados, autenticação, mapeamento de campos)
- Código de leitura do Active Directory (protocolo, filtros LDAP, atributos extraídos)
- Scripts de varredura de rede (ICMP ping, SNMP walk, port scan)
- Qualquer collector ou agente que fazia coleta periódica

#### 1.4 Modelos de dados que não foram incluídos nas 18 tabelas
- Entidades identificadas nos legados que não têm tabela correspondente no schema atual
- Campos importantes que existiam e não foram mapeados
- Relacionamentos entre entidades que não estão expressos nas FK atuais

#### 1.5 Configurações e metadados operacionais
- Listas de fabricantes conhecidos (OUI MAC address lookup)
- Mapeamentos de portas/serviços para classificação de ativos
- Thresholds e parâmetros configuráveis que existiam hard-coded nos legados
- Qualquer seed data ou dados de referência importantes

### Entregável esperado do Bloco 1
Uma lista priorizada de gaps, organizada em:
- **CRÍTICO**: deve ser implementado imediatamente (impacta funcionalidade core)
- **IMPORTANTE**: deve entrar na próxima sprint
- **BACKLOG**: valor real mas pode esperar

---

## BLOCO 2 — ANÁLISE PROFUNDA DA PIPELINE DE DADOS

### Objetivo
Entender e documentar **completamente** como os dados chegam desde as fontes externas até a interface do usuário. Cada camada precisa ser analisada com profundidade.

---

### 2.1 FONTES DE DADOS (Sources)

Analise cada fonte e documente:

#### Fonte A — Rede (Network Scan)
- **Protocolo de descoberta**: como fazemos o discovery? ICMP? ARP? SNMP?
- **Escopo**: quais subnets são varridas? Como a lista de subnets é mantida?
- **Frequência**: qual o intervalo entre varreduras? É configurável?
- **O que coletamos por ativo descoberto**:
  - IP, MAC, hostname (via reverse DNS ou SNMP)
  - Status online/offline
  - Fabricante (via OUI do MAC)
  - OS fingerprint (via SNMP sysDescr ou nmap)
  - Portas abertas / serviços detectados
  - SNMP community string (se responde)
- **Formato de saída do scanner**: JSON? CSV? Objeto Python direto?
- **Como lidamos com IPs que somem?** (asset offline vs asset removido da rede)

#### Fonte B — GLPI
- **Autenticação**: token de sessão? API key? Basic auth?
- **Endpoints consumidos**: listar todos os endpoints da API REST do GLPI que usamos
- **Entidades mapeadas**:
  - Computers → nosso `asset`
  - Users → nossa `identity`
  - Tickets → nosso `ticket`
  - Outros?
- **Frequência de sync**: pull periódico? webhook? manual?
- **Tratamento de conflitos**: se o mesmo ativo existe no scan de rede E no GLPI, qual prevalece? Como fazemos o merge/dedup?
- **Campos mapeados**: criar tabela de mapeamento GLPI field → nosso field

#### Fonte C — Active Directory (LDAP)
- **Conexão**: LDAP simples ou LDAPS? Porta? Bind DN?
- **Queries LDAP**:
  - Filtro para buscar usuários ativos
  - Filtro para buscar computadores do domínio
  - Atributos extraídos por objeto (sAMAccountName, mail, displayName, memberOf, lastLogon, etc.)
- **Frequência**: full sync vs delta sync (usando uSNChanged)?
- **Mapeamento**:
  - AD User → nossa `identity`
  - AD Computer → nosso `asset` (via hostname match?)
- **Grupos e roles**: como os grupos do AD mapeiam para roles no nosso sistema?

---

### 2.2 CAMADA DE INGESTÃO (Collectors/Workers)

Analise a arquitetura dos workers:

- **Como os collectors são implementados?** Celery tasks? APScheduler? asyncio background tasks? Scripts standalone?
- **Onde vivem no projeto?** `/app/collectors/`? `/app/workers/`?
- **Orquestração**:
  - Existe uma fila (Redis/RabbitMQ) entre o collector e o processador?
  - Como garantimos que um scan não sobrescreve outro em andamento?
  - Há retry automático em caso de falha?
- **Tabela `scan_job` e `scan_result`**: como estão sendo populadas? O collector grava diretamente ou via API?
- **Logging**: como rastreamos o histórico de execuções? O que vai para a tabela de eventos?

---

### 2.3 CAMADA DE PROCESSAMENTO (Normalization + Correlation)

Esta é a camada mais crítica. Analise profundamente:

#### Normalização
- Quando um dado bruto chega (ex: resultado de scan SNMP), como ele é transformado em um registro de `asset`?
- Há um pipeline de enriquecimento? (ex: MAC → OUI lookup → fabricante)
- Como lidamos com dados sujos/incompletos? (IP sem MAC, hostname sem IP, etc.)
- Existe um schema de validação (Pydantic) para cada tipo de dado ingerido?

#### Correlação (nosso `correlation` service)
- Como associamos um asset descoberto na rede com um computer do GLPI?
  - Por IP? Por hostname? Por MAC? Qual a ordem de precedência?
- Como associamos um asset com uma identidade (identity)?
  - Por `last_logged_user`? Por hostname match com AD computer? Por ambos?
- O que define um **orphan**? (asset sem identity? identity sem asset? ambos?)
- Como o score de cobertura é calculado?
- Existe um log de decisões de correlação? (audit trail de "por que esse asset foi vinculado a essa identity")

#### Deduplicação
- O que impede que um mesmo ativo seja registrado duas vezes? (scan + GLPI)
- Existe um campo de `external_id` ou `glpi_id` para rastrear origem?
- Como tratamos updates vs inserts? (upsert por qual chave?)

---

### 2.4 CAMADA DE PERSISTÊNCIA (PostgreSQL)

Para cada uma das 18 tabelas, analise:

- **Qual fonte(s) de dado alimenta essa tabela?**
- **Quem escreve nela?** (collector direto? service layer? API endpoint?)
- **Qual é o ciclo de vida de um registro?** (created → updated → archived/deleted?)
- **Índices existentes**: estão adequados para as queries mais frequentes?
- **A tabela `event`**: é nosso log central? Todos os outros serviços emitem eventos para ela?
- **A tabela `alert`**: como é gerada? Threshold automático? Correlação? Manual?
- **Estratégia de retenção**: o `retention` service está implementado? Como decide o que expira?

Produza um **diagrama de fluxo de dados** mapeando:
```
[Fonte] → [Collector] → [Fila?] → [Service] → [Tabela(s)]
```
Para cada fonte (Network, GLPI, AD).

---

### 2.5 CAMADA DE API (FastAPI Endpoints)

Para cada grupo de endpoints, analise:

- **Quais queries estão sendo executadas?** (SELECT com joins? Agregações? Window functions?)
- **Há N+1 queries?** (ex: buscar assets e depois fazer 1 query por asset para buscar identity)
- **Paginação**: está implementada consistentemente? Cursor-based ou offset?
- **Filtros**: os endpoints de listagem suportam filtro por subnet? por status? por fabricante?
- **Endpoints de agregação**: os KPIs do dashboard (total assets, coverage %, orphans count) são calculados on-the-fly ou há cache/materialized view?
- **Auth**: o gap identificado no `auth-timeline` (retorna 200 para users inexistentes) — revisar todos os endpoints que não validam existência do recurso antes de responder

---

### 2.6 CAMADA DE FRONTEND (React → API → UI)

Para cada página, analise:

#### CommandCenter (Dashboard)
- Quais endpoints são chamados ao carregar?
- Os KPIs são calculados pelo backend ou pelo frontend?
- Há polling para dados em tempo real? (ex: assets online agora)
- Os gráficos de fabricantes e cobertura — os dados vêm agregados do backend ou o frontend agrega?

#### Assets
- A busca é client-side ou server-side?
- Há virtualização de lista para grandes volumes? (ex: 10.000+ assets)
- O status online/offline é tempo real ou snapshot do último scan?

#### Identities
- As métricas SIEM — o que exatamente estamos calculando? De onde vêm os números?
- Há vinculação visual entre identity e seus assets?

#### Alerts
- Como alertas chegam ao frontend? Polling? SSE? WebSocket?
- Há ação disponível (acknowledge, assign, close)?

#### Correlation
- A página de orphans — lista todos os assets sem identity E todas as identities sem asset?
- Há ação de "vincular manualmente" um asset a uma identity?

#### Credentials
- As credenciais (SNMP community, WMI, SSH) são usadas pelo collector dinamicamente?
- Estão criptografadas em repouso no banco?

---

### 2.7 GAPS CRÍTICOS IDENTIFICADOS — PERGUNTAS DIRETAS

Responda objetivamente para cada item:

1. **O collector de rede está implementado?** Se não, o que existe? Apenas o stub/schema?
2. **O connector GLPI está implementado?** Consegue autenticar e buscar computers/users?
3. **O connector LDAP/AD está implementado?** Consegue fazer bind e executar queries?
4. **O `scan_job` scheduler está rodando?** Quem o dispara e com que frequência?
5. **O `correlation` service está ativo?** Ele roda periodicamente ou só sob demanda?
6. **O `retention` service está ativo?** Há dados sendo expirados?
7. **O `alert` service gera alertas automaticamente** ou apenas persiste os que são enviados via API?
8. **Os endpoints de KPI** retornam dados reais ou mocks/seed data?
9. **As credenciais SNMP/SSH** são realmente usadas em algum scan ou estão apenas no CRUD?
10. **Existe algum dado real** persistido no banco, ou ainda estamos em seed/fixture data?

---

### Entregável esperado do Bloco 2

1. **Diagrama de arquitetura de dados** completo (fontes → ingestão → processamento → persistência → API → frontend)
2. **Mapa de implementação atual**: o que está completo, parcial, ou apenas esqueletizado
3. **Plano de implementação priorizado**: o que precisa ser construído para que a plataforma tenha dados reais fluindo end-to-end
4. **Lista de decisões arquiteturais pendentes** que precisam de decisão antes de implementar (ex: pull vs push do GLPI, frequência de sync do AD, estratégia de dedup)

---

## INSTRUÇÃO FINAL

Por favor, realize essa análise de forma **sistemática e exaustiva**. Não assuma que algo está implementado sem verificar o código. Para cada item, indique claramente:

- ✅ **Implementado e funcional**
- ⚠️ **Parcialmente implementado** (o que falta)
- ❌ **Não implementado** (apenas schema/stub)
- ❓ **Não encontrado** (pode ter sido perdido nos legados)

O objetivo final é ter um **mapa completo e honesto** do estado real do projeto, para que possamos construir a pipeline de dados com zero surpresas.
