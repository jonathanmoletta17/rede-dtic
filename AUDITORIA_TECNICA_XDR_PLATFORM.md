# Auditoria Tecnica do XDR Platform

Data da auditoria: 2026-03-14

## 1. Escopo e metodo

Esta auditoria foi feita com quatro frentes combinadas:

- leitura do codigo do `frontend` e do `backend`;
- interrogacao da API publicada em `http://localhost:8099`;
- consultas no Postgres do proprio XDR (`xdr-platform-db-1`);
- consultas nas origens GLPI acessadas pelo worker (`DTIC` e `SIS`) e leitura dos logs do `arq-worker`.

Objetivo: mapear o projeto de ponta a ponta para servir de base a uma refatoracao tecnica e profissional, cobrindo telas, menus, modulos, contratos HTTP, pipeline de dados, tabelas, campos, integracoes e lacunas entre o que existe, o que esta populado e o que aparece na interface.

## 2. Resumo executivo

O `XDR Platform` atual e, na pratica, uma plataforma de visibilidade operacional focada em inventario GLPI, correlacao `identity <-> asset` e uma casca de funcionalidades XDR ainda nao completadas. A aplicacao ja possui:

- frontend React/Vite navegavel com 6 modulos visiveis e 1 modulo oculto;
- backend FastAPI com scheduler interno, worker `arq`, Redis e Postgres;
- ingestao real de GLPI MySQL para entidades, locations, usuarios, assets, monitores, softwares e correlacao automatica;
- estruturas de scan, alerta, eventos, sessoes observadas e LDAP/AD ja modeladas, mas ainda incompletas ou vazias.

O sistema esta funcional para:

- inventario de assets;
- listagem e perfil de identidades;
- correlacao basica por `glpi_user`;
- busca global;
- leitura do cofre de credenciais;
- exibicao de indicadores executivos do banco atual.

O sistema nao esta completo como XDR para:

- ingestao de eventos;
- geracao util de alertas;
- timeline de autenticacao real;
- scans de rede reais;
- sincronizacao LDAP/AD;
- sync de tickets GLPI;
- exposicao madura de scans e operacao no frontend.

## 3. Topologia do projeto

```text
xdr-platform/
  frontend/
    src/
      api/
      components/
      pages/
  backend/
    app/
      api/v1/
      connectors/
      models/
      schemas/
      services/
      workers/
    alembic/
  docker-compose.yml
  .env
```

## 4. Stack e arquitetura de runtime

| Camada | Tecnologia | Papel atual |
|---|---|---|
| UI | React 19 + React Router 7 + Vite 6 + Tailwind 4 + lucide-react | Navegacao, telas e tabelas |
| API | FastAPI 0.115 + Pydantic 2 | Endpoints REST do produto |
| ORM | SQLAlchemy 2 async + asyncpg | Persistencia no Postgres |
| Banco principal | PostgreSQL 15 | Modelo consolidado `xdr_*` |
| Fila | Redis 7 + arq | Jobs pesados e sync GLPI |
| Scheduler | APScheduler | Tarefas periodicas dentro do FastAPI |
| Origem GLPI | MySQL read-only via aiomysql | Fonte principal de usuarios, assets, monitores, softwares e tickets |
| Origem GLPI REST | httpx | Estrutura iniciada, hoje pouco usada |
| Seguranca | cryptography / Fernet | Encriptacao do cofre de credenciais |

Arquitetura operacional atual:

- `backend` sobe em `8099`, publica `/api/v1/*` e inicializa o scheduler no lifespan.
- `arq-worker` executa `run_glpi_sync`, `run_scan_job` e `run_ldap_sync`.
- `run_glpi_sync` sincroniza `dtic` e `sis`.
- `run_scan_job` existe, mas ainda e placeholder.
- `run_ldap_sync` existe, mas ainda e placeholder.

## 5. Inventario funcional end-to-end

### 5.1 Modulos do frontend

| Tela/modulo | Rota | APIs consumidas | Estado atual | Observacoes |
|---|---|---|---|---|
| Command Center | `/` | `GET /api/v1/dashboard` | Funcional | KPI executivo, fabricantes e scans recentes |
| Assets | `/assets` | `GET /api/v1/assets` | Funcional | Busca por texto, sem paginacao, sem filtros avancados expostos |
| Asset Detail | `/assets/:id` | `GET /api/v1/assets/{id}/full-profile` | Funcional com dados | Traz rede, monitores, softwares, tickets, alertas e inferencias |
| Identidades | `/identities` | `GET /api/v1/metrics/identities` | Funcional | Lista metrificada, sem paginacao, sem filtros de API expostos |
| Identity Detail | `/identities/:username` | `GET /api/v1/identities/{username}/full-profile` | Funcional com dados limitados | Quase todos os campos AD/SIEM estao vazios |
| SOC Console | `/alerts` | `GET /api/v1/alerts`, `PUT /api/v1/alerts/{id}/resolve`, `GET /api/v1/dashboard` | Funcional, mas sem dados | `xdr_alert` esta vazia |
| Correlacao | `/correlation` | `GET /api/v1/metrics/summary`, `GET /api/v1/correlation/mismatches` | Funcional | Mostra cobertura e listas de orfaos |
| Busca Global | `/search` | `GET /api/v1/search?q=...` | Funcional | Pesquisa identities e assets |
| Credenciais | `/credentials` | `GET/POST/DELETE /api/v1/credentials` | Implementado, mas oculto | Existe rota, mas nao ha item no menu lateral |

### 5.2 Funcionalidades backend sem tela atual

| Capacidade | API | Situacao |
|---|---|---|
| Healthcheck | `GET /health` | Publicado e funcional |
| Scans | `GET/POST /api/v1/scans`, `GET /api/v1/scans/{id}` | Publicado, mas sem tela no frontend |
| Webhook de ingestao | `POST /api/v1/ingestion/asset-hunter` | Publicado, mas sem tela |
| Timeline de autenticacao | `GET /api/v1/identities/{username}/auth-timeline` | Publicado, nao usado pelo frontend |
| Debug GLPI | arquivo `app/api/v1/debug.py` | Existe no codigo, nao esta montado no router |

### 5.3 Contrato HTTP publicado hoje

Superficie real levantada por OpenAPI:

- `GET /api/v1/dashboard`
- `GET /api/v1/assets`
- `GET /api/v1/assets/{asset_id}`
- `GET /api/v1/assets/{asset_id}/full-profile`
- `GET /api/v1/identities`
- `GET /api/v1/identities/{username}`
- `GET /api/v1/identities/{username}/full-profile`
- `GET /api/v1/identities/{username}/auth-timeline`
- `GET /api/v1/alerts`
- `PUT /api/v1/alerts/{alert_id}/resolve`
- `GET /api/v1/metrics/summary`
- `GET /api/v1/metrics/identities`
- `GET /api/v1/search`
- `GET /api/v1/correlation/mismatches`
- `GET /api/v1/credentials`
- `POST /api/v1/credentials`
- `DELETE /api/v1/credentials/{cred_id}`
- `POST /api/v1/ingestion/asset-hunter`
- `GET /api/v1/scans`
- `POST /api/v1/scans`
- `GET /api/v1/scans/{scan_id}`
- `GET /health`

Observacao importante: o OpenAPI nao documenta boa parte dos payloads reais porque varios endpoints nao usam `response_model`. Ou seja, a API existe, mas o contrato formal esta incompleto.

## 6. Estado real do banco da plataforma

### 6.1 Tabelas `xdr_*` e volume atual

| Tabela | Linhas | Papel no produto hoje |
|---|---:|---|
| `xdr_asset` | 822 | Inventario principal de assets |
| `xdr_asset_interface` | 36989 | Interfaces de rede, hoje com forte duplicacao |
| `xdr_asset_interface_ip` | 1 | Quase nao utilizado |
| `xdr_monitor` | 861 | Monitores vinculados a assets |
| `xdr_software` | 180409 | Inventario massivo de softwares |
| `xdr_identity` | 1449 | Identidades consolidadas |
| `xdr_correlation` | 769 | Vinculos identity-asset |
| `xdr_entity` | 174 | Entidades GLPI |
| `xdr_location` | 472 | Locations GLPI |
| `xdr_credential` | 4 | Cofre de credenciais |
| `xdr_scan_job` | 1 | Jobs de scan cadastrados |
| `xdr_alert` | 0 | Estrutura pronta, sem populacao |
| `xdr_event` | 0 | Estrutura pronta, sem populacao |
| `xdr_observed_session` | 0 | Estrutura pronta, sem populacao |
| `xdr_ticket` | 0 | Estrutura pronta, mas sync quebrado |
| `xdr_group` | 0 | Estrutura pronta, sem sync |
| `xdr_subnet` | 0 | Estrutura pronta, sem uso |
| `xdr_scan_result` | 0 | Estrutura pronta, sem uso real |
| `xdr_department` | 0 | Estrutura pronta, sem populacao |

### 6.2 Cobertura dos campos de asset

Levantamento no `xdr_asset`:

- `822/822` com `hostname`
- `781/822` com `ip`
- `814/822` com `serial`
- `822/822` com `manufacturer`
- `819/822` com `storage_total`
- `747/822` com `glpi_user`
- `806/822` com `contact`
- `821/822` com `last_glpi_sync`
- `0/822` com `subnet`
- `0/822` com `model`
- `0/822` com `cpu`
- `0/822` com `ram_gb`
- `0/822` com `mac_address` no asset raiz
- `0/822` com `full_metadata`

Leitura tecnica:

- a plataforma modela um asset bem mais rico do que entrega hoje;
- o dado de rede esta muito mais nas tabelas auxiliares do que no asset principal;
- `subnet` e `full_metadata` existem no schema, mas nao sao alimentados;
- `model`, `cpu`, `ram_gb` e `mac_address` nao entram pelo sync atual.

### 6.3 Cobertura dos campos de identity

Levantamento no `xdr_identity`:

- `1449/1449` com `display_name`
- `0/1449` com `dn`
- `0/1449` com `email`
- `0/1449` com `last_logon_timestamp`
- `0/1449` com `pwd_last_set`
- `0/1449` com `lockout_time != 0`
- `0/1449` com `bad_pwd_count != 0`
- `0/1449` com `logon_count != 0`
- `0/1449` com `role`
- `0/1449` com `department_id`
- `0/1449` com `location_id`

Leitura tecnica:

- a modelagem e de identidade AD/SIEM madura;
- a ingestao real, hoje, e de usuarios GLPI, nao de AD;
- quase todos os campos de risco e autenticacao existem no schema, mas nao entram por nenhuma pipeline ativa.

### 6.4 Cobertura de software e monitores

- `xdr_software`: `180409` linhas, `819` assets cobertos, `3233` nomes distintos, `9275` sem `publisher`, `10799` sem `version`.
- `xdr_monitor`: `861` linhas, `502` assets com monitores, `841` seriais distintos.

### 6.5 Dados modelados mas hoje nao exibidos ou pouco usados

Campos modelados no backend e pouco ou nada aproveitados pelo frontend atual:

- Asset: `bios_serial`, `asset_tag`, `os_version`, `entity_id`, `location_id`, `status_id`, `network_type`, `uptime_seconds`, `inventory_date`, `full_metadata`, `tenant`, `source`, `last_glpi_sync`, `contact`
- Identity: `email`, `dn`, `pwd_last_set`, `lockout_time`, `bad_password_time`, `account_expires`, `password_expiry`, `role`, `department_id`, `location_id`, `requires_monitor`
- Ticket: toda a tabela
- Event: toda a tabela
- ScanResult: toda a tabela
- Group / Department / Subnet: inteiros

## 7. Integracoes e origens de dados

### 7.1 Fontes configuradas

| Origem | Tipo | Uso atual |
|---|---|---|
| Postgres interno do XDR | Banco principal | Fonte do frontend e da API |
| Redis | Fila / job broker | `arq`, scheduler e scans |
| GLPI MySQL DTIC | Leitura direta | Fonte principal de assets, users, softwares, monitores e tickets |
| GLPI MySQL SIS | Leitura direta | Fonte principal de users, entities, locations e tickets |
| GLPI REST DTIC/SIS | API externa | Estrutura presente, pouco usada no fluxo atual |

### 7.2 Volume das fontes GLPI

#### DTIC

- `glpi_entities`: 88
- `glpi_locations`: 50
- `glpi_users`: 1322 ativos
- `glpi_computers`: 829
- `glpi_tickets`: 12725
- `glpi_networkports`: 2591
- `glpi_monitors`: 953
- `glpi_items_softwareversions`: 231739 vinculos

#### SIS

- `glpi_entities`: 86
- `glpi_locations`: 422
- `glpi_users`: 1121 ativos
- `glpi_computers`: 0
- `glpi_tickets`: 6889
- `glpi_networkports`: 0
- `glpi_monitors`: 0
- `glpi_items_softwareversions`: 0

Leitura tecnica:

- hoje, o inventario de assets do XDR e praticamente `DTIC + 1 asset vindo de ingestao externa`;
- `SIS` alimenta identities, entities e locations, mas nao assets;
- existe backlog de tickets grande na origem, mas `xdr_ticket` continua zerada.

### 7.3 Tabelas GLPI tocadas pelo conector e potencial de dados

| Tabela GLPI | Uso atual no sync | Campos usados hoje | Campos relevantes disponiveis e nao ingeridos |
|---|---|---|---|
| `glpi_entities` | Sync de entidades | `id`, `name`, `completename` | endereco, emails, LDAP DN, calendarios, coordenadas, `agent_base_url` |
| `glpi_locations` | Sync de locations | `id`, `name`, `completename` | endereco completo, sala, building, coordenadas |
| `glpi_users` | Sync de identities | `id`, `name`, `realname`, `firstname`, `is_active`, `is_deleted` | `user_dn`, `last_login`, telefones, `groups_id`, `users_id_supervisor`, timezone, nickname, picture |
| `glpi_computers` | Sync de assets | `id`, `name`, `serial`, `entities_id`, `locations_id`, `contact`, `glpi_user`, `operating_system`, `manufacturer`, `device_type_name` | `otherserial` (asset tag), `comment`, `contact_num`, `users_id_tech`, `groups_id_tech`, `states_id`, `uuid`, `last_inventory_update`, modelo/linha via tabelas relacionadas |
| `glpi_items_disks` | Enriquecimento de storage | `totalsize`, `freesize` | `device`, `mountpoint`, file system, criptografia |
| `glpi_computerantiviruses` | Enriquecimento de AV | `name`, `is_active` | versao, assinatura, `is_uptodate`, expiracao |
| `glpi_networkports` + `glpi_networknames` + `glpi_ipaddresses` | Interfaces de rede | `mac`, `name`, `ip.name` | MTU, velocidade, duplex, `ifstatus`, trafego, erros, `lastup`, FQDN, rede/IP version |
| `glpi_tickets` + `glpi_items_tickets` | Tickets | `id`, `title`, `status`, `priority`, `date_creation`, `date_solved`, relacao com asset | `content`, urgencia, impacto, categoria, requester, SLA/OLA, waiting duration |
| `glpi_monitors` + `glpi_computers_items` | Monitores | `serial`, `name`, `manufacturer` | tamanho, HDMI, DisplayPort, pivot, speaker, monitor model, state |
| `glpi_items_softwareversions` + `glpi_softwareversions` + `glpi_softwares` | Softwares | nome, versao, fabricante | categoria, arquitetura, visibilidade helpdesk, validade, fotos, estado |

### 7.4 Inventario bruto de colunas das tabelas GLPI ja consultadas

Este inventario e util para a futura refatoracao da pipeline, porque mostra o que ja esta acessivel sem depender de novas credenciais ou novas integracoes.

```text
glpi_entities: id, name, entities_id, completename, comment, level, sons_cache, ancestors_cache, registration_number, address, postcode, town, state, country, website, phonenumber, fax, email, admin_email, admin_email_name, from_email, from_email_name, noreply_email, noreply_email_name, replyto_email, replyto_email_name, notification_subject_tag, ldap_dn, tag, authldaps_id, mail_domain, entity_ldapfilter, mailing_signature, cartridges_alert_repeat, consumables_alert_repeat, use_licenses_alert, send_licenses_alert_before_delay, use_certificates_alert, send_certificates_alert_before_delay, certificates_alert_repeat_interval, use_contracts_alert, send_contracts_alert_before_delay, use_infocoms_alert, send_infocoms_alert_before_delay, use_reservations_alert, use_domains_alert, send_domains_alert_close_expiries_delay, send_domains_alert_expired_delay, autoclose_delay, autopurge_delay, notclosed_delay, calendars_strategy, calendars_id, auto_assign_mode, tickettype, max_closedate, inquest_config, inquest_rate, inquest_delay, inquest_URL, autofill_warranty_date, autofill_use_date, autofill_buy_date, autofill_delivery_date, autofill_order_date, tickettemplates_strategy, tickettemplates_id, changetemplates_strategy, changetemplates_id, problemtemplates_strategy, problemtemplates_id, entities_strategy_software, entities_id_software, default_contract_alert, default_infocom_alert, default_cartridges_alarm_threshold, default_consumables_alarm_threshold, delay_send_emails, is_notif_enable_default, inquest_duration, date_mod, date_creation, autofill_decommission_date, suppliers_as_private, anonymize_support_agents, display_users_initials, contracts_strategy_default, contracts_id_default, enable_custom_css, custom_css_code, latitude, longitude, altitude, transfers_strategy, transfers_id, agent_base_url
glpi_locations: id, entities_id, is_recursive, name, locations_id, completename, comment, level, ancestors_cache, sons_cache, address, postcode, town, state, country, building, room, latitude, longitude, altitude, date_mod, date_creation
glpi_users: id, name, password, password_last_update, phone, phone2, mobile, realname, firstname, locations_id, language, use_mode, list_limit, is_active, comment, auths_id, authtype, last_login, date_mod, date_sync, is_deleted, profiles_id, entities_id, usertitles_id, usercategories_id, date_format, number_format, names_format, csv_delimiter, is_ids_visible, use_flat_dropdowntree, show_jobs_at_login, priority_1, priority_2, priority_3, priority_4, priority_5, priority_6, followup_private, task_private, default_requesttypes_id, password_forget_token, password_forget_token_date, user_dn, registration_number, show_count_on_tabs, refresh_views, set_default_tech, personal_token, personal_token_date, api_token, api_token_date, cookie_token, cookie_token_date, display_count_on_home, notification_to_myself, duedateok_color, duedatewarning_color, duedatecritical_color, duedatewarning_less, duedatecritical_less, duedatewarning_unit, duedatecritical_unit, display_options, is_deleted_ldap, pdffont, picture, begin_date, end_date, keep_devices_when_purging_item, privatebookmarkorder, backcreated, task_state, palette, page_layout, fold_menu, fold_search, savedsearches_pinned, timeline_order, itil_layout, richtext_layout, set_default_requester, lock_autolock_mode, lock_directunlock_notification, date_creation, highcontrast_css, plannings, sync_field, groups_id, users_id_supervisor, timezone, default_dashboard_central, default_dashboard_assets, default_dashboard_helpdesk, default_dashboard_mini_ticket, default_central_tab, nickname
glpi_computers: id, entities_id, name, serial, otherserial, contact, contact_num, users_id_tech, groups_id_tech, comment, date_mod, autoupdatesystems_id, locations_id, networks_id, computermodels_id, computertypes_id, is_template, template_name, manufacturers_id, is_deleted, is_dynamic, users_id, groups_id, states_id, ticket_tco, uuid, date_creation, is_recursive, last_inventory_update
glpi_items_operatingsystems: id, items_id, itemtype, operatingsystems_id, operatingsystemversions_id, operatingsystemservicepacks_id, operatingsystemarchitectures_id, operatingsystemkernelversions_id, license_number, licenseid, operatingsystemeditions_id, date_mod, date_creation, is_deleted, is_dynamic, entities_id, is_recursive
glpi_operatingsystems: id, name, comment, date_mod, date_creation
glpi_items_disks: id, entities_id, itemtype, items_id, name, device, mountpoint, filesystems_id, totalsize, freesize, is_deleted, is_dynamic, encryption_status, encryption_tool, encryption_algorithm, encryption_type, date_mod, date_creation
glpi_computerantiviruses: id, computers_id, name, manufacturers_id, antivirus_version, signature_version, is_active, is_deleted, is_uptodate, is_dynamic, date_expiration, date_mod, date_creation
glpi_networkports: id, items_id, itemtype, entities_id, is_recursive, logical_number, name, instantiation_type, mac, comment, is_deleted, is_dynamic, date_mod, date_creation, ifmtu, ifspeed, ifinternalstatus, ifconnectionstatus, iflastchange, ifinbytes, ifinerrors, ifoutbytes, ifouterrors, ifstatus, ifdescr, ifalias, portduplex, trunk, lastup
glpi_networknames: id, entities_id, items_id, itemtype, name, comment, fqdns_id, ipnetworks_id, is_deleted, is_dynamic, date_mod, date_creation
glpi_ipaddresses: id, entities_id, items_id, itemtype, version, name, binary_0, binary_1, binary_2, binary_3, is_deleted, is_dynamic, mainitems_id, mainitemtype
glpi_tickets: id, entities_id, name, date, closedate, solvedate, date_mod, users_id_lastupdater, status, users_id_recipient, requesttypes_id, content, urgency, impact, priority, itilcategories_id, type, global_validation, slas_id_ttr, slas_id_tto, slalevels_id_ttr, time_to_resolve, time_to_own, begin_waiting_date, sla_waiting_duration, ola_waiting_duration, olas_id_tto, olas_id_ttr, olalevels_id_ttr, ola_ttr_begin_date, internal_time_to_resolve, internal_time_to_own, waiting_duration, close_delay_stat, solve_delay_stat, takeintoaccount_delay_stat, actiontime, is_deleted, locations_id, validation_percent, date_creation
glpi_items_tickets: id, itemtype, items_id, tickets_id
glpi_monitors: id, entities_id, name, date_mod, contact, contact_num, users_id_tech, groups_id_tech, comment, serial, otherserial, size, have_micro, have_speaker, have_subd, have_bnc, have_dvi, have_pivot, have_hdmi, have_displayport, locations_id, monitortypes_id, monitormodels_id, manufacturers_id, is_global, is_deleted, is_template, template_name, users_id, groups_id, states_id, ticket_tco, is_dynamic, autoupdatesystems_id, uuid, date_creation, is_recursive
glpi_computers_items: id, items_id, computers_id, itemtype, is_deleted, is_dynamic
glpi_items_softwareversions: id, items_id, itemtype, softwareversions_id, is_deleted_item, is_template_item, entities_id, is_deleted, is_dynamic, date_install
glpi_softwareversions: id, entities_id, is_recursive, softwares_id, states_id, name, arch, comment, operatingsystems_id, date_mod, date_creation
glpi_softwares: id, entities_id, is_recursive, name, comment, locations_id, users_id_tech, groups_id_tech, is_update, softwares_id, manufacturers_id, is_deleted, is_template, template_name, date_mod, users_id, groups_id, ticket_tco, is_helpdesk_visible, softwarecategories_id, is_valid, date_creation, pictures
```

## 8. Mapeamento de dados: origem -> plataforma -> UI

### 8.1 O que a UI realmente mostra hoje

| Dominio | A UI mostra hoje | A fonte existe? | O backend modela? | Observacao |
|---|---|---|---|---|
| Assets | hostname, nome, IP, OS, tipo, fabricante, status online, monitores, softwares | Sim | Sim | E o dominio mais maduro |
| Identities | username, display_name, ativo/inativo, risk score, bad password, failed logons 24h | Parcial | Sim | O backend modela muito mais do que entra de fato |
| Correlacao | cobertura, assets sem dono, identities sem asset | Sim | Sim | Regras ainda muito simples |
| Alerts | estrutura visual pronta | Nao, hoje `xdr_alert` vazia | Sim | Console ainda sem alimentacao real |
| Tickets | apenas dentro do Asset/Identity detail, se existissem | Sim | Sim | Sync quebrado; UI nao recebe nada |
| Scans | somente contador recente no dashboard | Parcial | Sim | Motor de scan ainda placeholder |
| Sessions | secoes no detail | Nao alimentado | Sim | `xdr_observed_session` vazia |
| Event timeline | API existe | Nao alimentado | Sim | `xdr_event` vazia |

### 8.2 Dados disponiveis na origem e ainda nao incorporados ao produto

Ha uma reserva grande de dados ja acessiveis via GLPI, mas ainda nao ingeridos ou surfacados:

- usuarios: `user_dn`, `last_login`, telefones, supervisor, grupo, timezone;
- computadores: `otherserial`, `comment`, `contact_num`, `states_id`, `uuid`, `last_inventory_update`;
- interfaces de rede: status, velocidade, duplex, bytes, erros, `lastup`;
- disks: mountpoint, file system, criptografia;
- antivirus: versao, assinatura, `is_uptodate`, expiracao;
- tickets: `content`, `urgency`, `impact`, `itilcategories_id`, SLA/OLA, `users_id_recipient`;
- monitores: `size`, `have_hdmi`, `have_displayport`, `have_pivot`, `states_id`;
- softwares: `arch`, categoria, visibilidade helpdesk, validade.

## 9. Achados tecnicos criticos

### 9.1 Colisao multi-tenant em identities

O produto sincroniza usuarios de `dtic` e `sis`, mas `xdr_identity.username` e unico global e o upsert e feito por `username`. O efeito real ja aparece nos dados:

- origem `dtic`: `1320` usernames normalizados;
- origem `sis`: `1121` usernames normalizados;
- uniao das duas origens: `1343`;
- overlap entre tenants: `1098`.

Implicacao:

- o tenant final gravado em `xdr_identity` nao representa a origem completa do usuario;
- o sync do segundo tenant pode sobrescrever `glpi_id`, `display_name`, `tenant` e `is_active` do primeiro;
- a plataforma nao esta pronta para multitenancy real de identities.

### 9.2 Cobertura de correlacao calculada com numerador inconsistente

`/api/v1/metrics/summary` calcula `identity_coverage_pct` usando todas as identities correlacionadas, inclusive inativas.

Numeros reais:

- active identities: `1335`
- distinct identities correlacionadas no total: `557`
- distinct identities correlacionadas e ativas: `552`
- active identities sem correlacao: `783`

Ou seja:

- o dashboard mostra `41.7%` (`557 / 1335`);
- a conta consistente com identities ativas seria `41.3%` (`552 / 1335`);
- a tela de mismatches e o KPI nao falam exatamente da mesma base.

### 9.3 Regra de correlacao implementada nao bate com o texto da tela

A tela de correlacao afirma usar `glpi_user / contact`, mas `CorrelationService.run_exact_match()` usa apenas `glpi_user`.

Estado real no banco:

- assets sem `glpi_user`: `74`
- assets com `contact` preenchido e sem `glpi_user`: `62`

Implicacao:

- a plataforma deixa cobertura na mesa;
- a UI sugere uma logica que o backend nao implementa.

### 9.4 Sync de tickets GLPI esta quebrado

Os logs do worker mostram repetidamente:

```text
[dtic] Error syncing tickets: priority
[sis] Error syncing tickets: priority
```

Causa tecnica:

- `GLPIService.sync_tenant()` tenta montar/upsertar `priority`;
- `Ticket` e `xdr_ticket` nao possuem a coluna `priority`.

Consequencia:

- `xdr_ticket` permanece zerada;
- telas de Asset Detail e Identity Detail nunca recebem tickets reais.

### 9.5 Sync de interfaces gera duplicacao sistemica e perde IPs

Indicadores encontrados:

- `36989` linhas em `xdr_asset_interface` para `822` assets;
- `2129` combinacoes duplicadas `asset_id + name + mac_address`;
- apenas `1` linha em `xdr_asset_interface_ip`;
- o detalhe de asset mostra varias interfaces repetidas e quase sempre sem IP.

Causa tecnica:

- o sync insere interfaces com `on_conflict_do_nothing()`, mas a tabela nao tem constraint unica util para impedir duplicatas;
- o sync de GLPI atual atualiza `xdr_asset.ip`, mas nao popula `xdr_asset_interface_ip`;
- o detail monta IPs a partir de `xdr_asset_interface_ip`, portanto a UI recebe interfaces sem IP.

### 9.6 Sync de monitores tambem esta degradado

Log real do worker:

```text
[dtic] Error syncing monitors: Multiple rows were found when one or none was required
```

Leitura tecnica:

- a duplicacao de dados auxiliares ja afeta o sync de monitores;
- o fluxo de enrichment com joins e consultas `scalar_one_or_none()` fica fragil quando o banco perde unicidade logica.

### 9.7 Deriva entre frontend, backend e schemas

Ha varios pontos de drift de contrato:

- a UI de alertas tenta navegar com `a.asset_id`, mas `GET /api/v1/alerts` nao devolve `asset_id`;
- a rota `/credentials` existe, mas nao esta no menu lateral;
- `AssetFullProfile` e `IdentityFullProfile` em `app/schemas` estao desatualizados em relacao ao payload real retornado pelos services;
- a criacao de credencial no frontend oferece `windows`, `snmp` e `local`, enquanto o backend documenta `windows`, `snmp_v2`, `snmp_v3`, `ssh`.

### 9.8 O frontend nao expoe a maior parte da capacidade do backend

Exemplos:

- sem tela de scans;
- sem tela de subnets;
- sem tela para tickets;
- sem visualizacao de entities/locations/departments/groups;
- sem operacao do webhook de ingestao;
- sem consumo da timeline `/auth-timeline`;
- sem paginacao real em `assets` e `identities`.

Hoje:

- `assets` carrega no maximo `200` itens por vez, mas ha `822`;
- `identities` carrega no maximo `500`, mas ha `1449`.

### 9.9 Escopo XDR ainda e parcialmente estrutural

Tabelas que sustentariam comportamento mais proximo de XDR estao vazias:

- `xdr_event`
- `xdr_alert`
- `xdr_observed_session`
- `xdr_scan_result`
- `xdr_group`
- `xdr_subnet`

Isso significa que a aplicacao ja tem casca e schema de XDR, mas ainda esta fortemente centrada em GLPI.

### 9.10 Fragilidade de ambiente de desenvolvimento

Foi possivel verificar que o Node dentro da distro `NVIDIA-Workbench` esta em `v12.22.9`, enquanto o projeto do frontend depende de Vite 6 e React 19.

Consequencia pratica:

- rodar o frontend pelo Node Linux atual falha;
- a experiencia de desenvolvimento depende de um runtime especifico, nao claramente padronizado.

### 9.11 Problemas de apresentacao/encoding

Ha varios textos com mojibake no frontend (`CorrelaÃ§Ã£o`, `VisÃ£o`, `seguranÃ§a`, etc.), o que indica arquivos com encoding inconsistente.

## 10. O que esta pronto, o que esta parcial, o que esta ausente

### 10.1 Pronto ou quase pronto

- inventario de assets vindos de GLPI DTIC;
- inventario de softwares;
- inventario de monitores;
- entities e locations;
- identities basicas de GLPI;
- correlacao simples por username;
- busca global;
- cofre de credenciais com senha encriptada;
- scheduler + worker + Redis + Postgres.

### 10.2 Parcial

- perfil detalhado de identity;
- correlacao por ownership;
- camada de rede;
- modulo de alertas;
- modulo de scans;
- integracao GLPI REST.

### 10.3 Ausente ou placeholder

- scan engine real;
- sync LDAP/AD;
- pipeline de eventos;
- pipeline de sessoes observadas;
- sync de tickets funcional;
- UI operacional para scans e administracao tecnica;
- tratamento multitenant robusto em identities.

## 11. Diretrizes para a refatoracao

### 11.1 Linha 1: consertar o modelo de dados antes de ampliar a UI

Prioridade alta:

- corrigir unicidade tenant-aware de `identity` e `asset`;
- criar constraints reais para interfaces e IPs;
- separar claramente dado consolidado de dado bruto de origem;
- revisitar o papel de `tenant` em tabelas centrais.

### 11.2 Linha 2: refazer a pipeline de ingestao por dominios

Separar em pipelines explicitas:

- `GLPI inventory pipeline`
- `GLPI ticket pipeline`
- `AD/LDAP identity pipeline`
- `scan pipeline`
- `event/alert pipeline`

Cada pipeline deve ter:

- contrato de entrada;
- tabela raw/staging quando fizer sentido;
- regras de dedupe;
- observabilidade de execucao;
- metrica de qualidade.

### 11.3 Linha 3: estabilizar os contratos HTTP

- padronizar `response_model` em toda a API;
- versionar payloads de detalhe;
- alinhar frontend e backend em tipos e nomes de campo;
- tornar OpenAPI uma fonte confiavel de contrato.

### 11.4 Linha 4: separar o que e modulo produto do que e back-office

Sugestao de agrupamento futuro:

- `Operacao`: command center, alerts, correlation, global search
- `Inventario`: assets, softwares, monitores, entities, locations
- `Identidade`: identities, auth timeline, sessoes
- `Coleta`: scans, webhooks, conectores, credenciais
- `Governanca tecnica`: health, jobs, logs, metrics de ingestao

### 11.5 Linha 5: transformar o produto em XDR real, se esse for o objetivo

Para sair de "portal de inventario com correlacao" e entrar em "XDR":

- alimentar `xdr_event`;
- alimentar `xdr_observed_session`;
- ligar eventos a identities e assets;
- gerar `xdr_alert` por regras observaveis e nao apenas por placeholders;
- expor timelines e triagem operacional no frontend.

## 12. Sequenciamento recomendado

1. Corrigir integridade de dados e tenancy (`identity`, `asset`, interfaces, IPs).
2. Consertar o sync de tickets e o sync de monitores.
3. Revisar o conector GLPI para ingerir campos hoje disponiveis e nao usados.
4. Completar ou remover temporariamente os placeholders de scan, LDAP e eventos.
5. Alinhar contratos HTTP e types do frontend.
6. Reorganizar o frontend entre modulos de produto e modulos tecnicos.
7. So depois disso expandir a UX e a navegacao.

## 13. Conclusao

O XDR Platform ja tem um nucleo tecnico relevante, mas ainda nao e um XDR maduro. Ele esta mais proximo de uma plataforma de inventario e ownership baseada em GLPI, com base arquitetural pronta para evoluir.

O principal valor desta auditoria nao e apenas listar o que ha em tela, e sim explicitar o que existe por baixo:

- dado de origem disponivel;
- dado ingerido;
- dado consolidado;
- dado exposto;
- dado modelado mas nao utilizado;
- bugs estruturais que impedem a evolucao segura.

Esse mapa ja permite iniciar uma refatoracao com criterio, evitando atacar so a interface e preservando as correcoes mais importantes na base de dados, nos conectores e nos contratos entre camadas.
