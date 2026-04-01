# Runbook - External Source Safety - 2026-03-17

## Objetivo

Definir a regra operacional para qualquer sincronizacao do `xdr-platform` com fontes externas.

## Regra

- o `xdr-platform` pode gravar somente na sua propria base canonica
  - `xdr_db`
- Active Directory e GLPI sao fontes externas somente leitura
- qualquer alteracao em base GLPI, AD ou outro sistema terceiro fica fora do escopo operacional padrao
- qualquer excecao exige aprovacao explicita do usuario

## Controles aplicados

### Active Directory

- o coletor LDAP usa apenas operacoes de bind e search
- nao existe trilha de escrita LDAP implementada no backend

Arquivos relevantes:

- `/home/workbench/code/apps/xdr-platform/backend/app/services/ad_ldap_service.py`
- `/home/workbench/code/apps/xdr-platform/backend/app/workers/arq_worker.py`

### GLPI

- o conector MySQL do GLPI foi endurecido para abrir sessao com:
  - `SET SESSION TRANSACTION READ ONLY`
- a camada de ingestao continua fazendo `SELECT` no GLPI e `UPSERT` apenas na base `xdr_db`

Arquivos relevantes:

- `/home/workbench/code/apps/xdr-platform/backend/app/connectors/glpi_mysql.py`
- `/home/workbench/code/apps/xdr-platform/backend/app/services/glpi_service.py`

## Procedimento seguro para sincronizacao AD

1. nao persistir credencial pessoal em `.env`
2. injetar credencial apenas na execucao manual
3. validar `probe_access`
4. validar `dry_run`
5. somente entao executar sync real para `xdr_db`
6. conferir impacto no banco canonico e na interface

Script de apoio:

- `/home/workbench/code/apps/xdr-platform/laboratorio/scripts/run_ad_sync_once.py`

## Fora do escopo automatico

- criacao ou alteracao de usuarios no AD
- alteracao de senha no AD
- escrita em tabelas GLPI
- manutencao de schema em bases externas
