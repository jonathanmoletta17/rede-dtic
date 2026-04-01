# AD Sync Execution - 2026-03-17

## Escopo desta rodada

- mutacao apenas na base canonica do produto:
  - `xdr_db`
- nenhuma escrita em Active Directory
- nenhuma escrita em bases GLPI
- credencial usada apenas em memoria para validacao e sync manual
- agendamento automatico mantido desabilitado:
  - `AD_LDAP_ENABLED=false`

## Guardrails aplicados

- `LDAPS` validado no dominio `PPIRATINI.INTRA.RS.GOV.BR`
- bind LDAP validado apenas via `UPN`
- conector MySQL do GLPI endurecido com sessao `READ ONLY`
- cliente LDAP corrigido para:
  - nao depender de bootstrap de schema remoto
  - normalizar atributos escalares do AD
  - reparar/mesclar registros LDAP legados com valores serializados como lista

Arquivos principais:

- `/home/workbench/code/apps/xdr-platform/backend/app/services/ad_ldap_service.py`
- `/home/workbench/code/apps/xdr-platform/backend/app/connectors/glpi_mysql.py`
- `/home/workbench/code/apps/xdr-platform/laboratorio/scripts/run_ad_sync_once.py`
- `/home/workbench/code/apps/xdr-platform/docs/RUNBOOK_EXTERNAL_SOURCE_SAFETY_2026-03-17.md`

## Execucao realizada

### 1. Bind e busca autenticada

Credencial validada:

- `jonathan-moletta@PPIRATINI.INTRA.RS.GOV.BR`

Resultado no runtime final:

- `user_search_ok=true`
- `group_search_ok=true`
- amostra de usuarios e grupos retornada corretamente

### 2. Primeira carga real

Resultado da primeira sincronizacao real na base `xdr_db`:

- `users_seen=779`
- `users_created=779`
- `groups_seen=418`
- `groups_created=418`

### 3. Correcao de qualidade da carga

Foi detectado defeito de normalizacao na primeira carga:

- campos escalares estavam sendo persistidos como texto de lista
  - exemplo: `['usuario']`

Foi implementado reparo idempotente na rotina de sync:

- `repaired_identities=19`
- `merged_identities=760`
- `repaired_groups=418`
- `merged_groups=0`

Resultado da segunda sincronizacao:

- `users_created=0`
- `users_updated=779`
- `groups_created=0`
- `groups_updated=418`

## Estado final da base XDR

Contagens finais em `xdr_db`:

- `xdr_identity = 2640`
- `xdr_identity` com `dn` preenchido = `779`
- `xdr_group = 418`
- `xdr_identity` tenant `dtic` = `1444`
- `xdr_identity` tenant `dtic` com `dn` = `779`
- service accounts `dtic` detectadas = `3`
- contas `dtic` desabilitadas = `122`
- identidades `dtic` com `bad_pwd_count > 0` = `32`

Sanidade final:

- usernames com wrapper `[` = `0`
- dns com wrapper `[` = `0`
- grupos com wrapper `[` = `0`

## Estado final da API

### Dashboard

`GET /api/v1/dashboard`

- `total_identities = 1462`
- `active_identities = 1382`
- `identity_coverage_pct = 39.2`
- `identity_ad_coverage_pct = 53.3`
- `asset_coverage_pct = 89.5`

### Identities raw

`GET /api/v1/metrics/identities?mode=raw`

Validado:

- `username` sem wrappers
- `display_name` sem wrappers
- `dn` sem wrappers
- `bad_pwd_count` populado quando presente

Exemplo operacional identificado:

- `monise-follmann` com `bad_pwd_count = 20`
- `everson-deantoni` com `bad_pwd_count = 5`

## Estado final da interface

Validacao real feita em `http://localhost:5173`:

### Command Center

- `Identidades canonicas = 1462`
- `AD coverage = 53.3%`
- banner operacional segue honesto sobre a degradacao de telemetria `prod`

### Identidade e Acesso

- tela mostra `1462` identidades
- banner explicita cobertura parcial de AD
- cards mostram:
  - cobertura DN `53.3%`
  - ultimo logon `49.2%`
  - `32` identidades com `bad pwd`

### Identity Detail

Rota validada:

- `/identities/yasmine-freitas`

Campos confirmados na UI:

- `DN (AD)`
- `Último Logon`
- contexto canonico
- vinculo com asset

## Runtime Docker

O stack ativo foi reconstruido para incluir `ldap3`:

- `backend`
- `arq-worker`

Validacao apos rebuild:

- `import ldap3` passou dentro do container `backend`
- `probe_access` autenticado passou dentro do container `backend`

## Limite operacional restante

Nao habilitei sync agendado com a credencial pessoal validada nesta rodada.

Motivo:

- operacionalmente incorreto persistir credencial de usuario em `.env`
- a proxima etapa correta e provisionar conta de servico `read-only` em formato `UPN`

## Decisao

O `xdr-platform` agora:

- consegue autenticar no AD
- consegue coletar usuarios e grupos reais
- persiste esse dado na base canonica do produto
- expoe o enriquecimento na API e na UI
- faz isso sem alterar bases externas
