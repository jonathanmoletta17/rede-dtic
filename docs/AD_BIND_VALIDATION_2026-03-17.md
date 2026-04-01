# AD Bind Validation - 2026-03-17

## Resultado

Foi possivel validar acesso autenticado ao Active Directory a partir do `xdr-platform`.

O bind funcionou com a credencial do usuario `jonathan-moletta` quando enviada no formato `UPN`.

Formato validado:

- `jonathan-moletta@PPIRATINI.INTRA.RS.GOV.BR`

Formatos que falharam para a mesma senha:

- `jonathan-moletta`
- `PPIRATINI\jonathan-moletta`
- `INTRA\jonathan-moletta`
- `jonathan-moletta@INTRA.RS.GOV.BR`

## Escopo validado

Hosts validados:

- `ppiratiniocidc01.ppiratini.intra.rs.gov.br:636`
- `piratinipaedc01.ppiratini.intra.rs.gov.br:636`
- `piratinipaedc02.ppiratini.intra.rs.gov.br:636`
- `ppiratiniocidc01.ppiratini.intra.rs.gov.br:3269`
- `ppiratiniocidc01.ppiratini.intra.rs.gov.br:389` com `StartTLS`

## Resultado funcional no app

Depois do ajuste no cliente LDAP, o fluxo real do app passou a funcionar com bind autenticado:

- `probe_access`: `user_search_ok=true`
- `probe_access`: `group_search_ok=true`
- `sync_directory(dry_run=true)`:
  - `users_seen=779`
  - `groups_seen=418`
  - `users_created=779`
  - `groups_created=418`

## Correcao aplicada

Foi identificado um bug real no bootstrap LDAP do backend.

Antes:

- o cliente criava `Server(..., get_info=ALL)`
- com bind autenticado por `UPN`, a leitura do `rootDSE` quebrava com:
  - `invalid attribute type defaultNamingContext`

Depois:

- o cliente passou a usar `get_info=NONE`
- a leitura do `rootDSE` e o `probe_access` autenticado ficaram estaveis

Arquivo alterado:

- `/home/workbench/code/apps/xdr-platform/backend/app/services/ad_ldap_service.py`

## Credencial de administrador testada

Tambem foi testada a credencial informada como `.\administrador`.

Nenhum dos formatos LDAP testados autenticou com sucesso:

- `.\administrador`
- `administrador`
- `Administrator`
- `PPIRATINI\administrador`
- `PPIRATINI\Administrator`
- `administrador@PPIRATINI.INTRA.RS.GOV.BR`
- `Administrator@PPIRATINI.INTRA.RS.GOV.BR`

Resultado observado em todos os DCs testados:

- `invalidCredentials`
- AD error data `52e`

Leitura tecnica:

- essa credencial nao e valida para bind LDAP nesses formatos
- ou a senha nao corresponde ao principal LDAP esperado
- ou `.\administrador` representa contexto local e nao identidade do dominio para LDAP

## Evidencias

- `/home/workbench/code/apps/xdr-platform/laboratorio/evidencias/20260317_ad_bind_validation/jonathan_bind_validation.json`
- `/home/workbench/code/apps/xdr-platform/laboratorio/evidencias/20260317_ad_bind_validation/administrador_bind_validation.json`

## Decisao operacional

Para o `xdr-platform`, o contrato de bind deve ser definido assim:

- usar `UPN` em `AD_LDAP_BIND_USER`
- manter `LDAPS` como padrao
- substituir credencial pessoal por conta de servico dedicada na proxima etapa

Exemplo:

```bash
AD_LDAP_BIND_USER=svc_xdr_ldap@PPIRATINI.INTRA.RS.GOV.BR
AD_LDAP_BIND_PASSWORD=...
AD_LDAP_HOST=ppiratiniocidc01.ppiratini.intra.rs.gov.br
AD_LDAP_PORT=636
AD_LDAP_USE_SSL=true
AD_LDAP_BASE_DN=DC=PPIRATINI,DC=INTRA,DC=RS,DC=GOV,DC=BR
```
