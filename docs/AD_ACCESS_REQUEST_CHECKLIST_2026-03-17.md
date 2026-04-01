# AD Access Request Checklist - 2026-03-17

## Objetivo

Solicitar o minimo necessario para habilitar a coleta de identidades do `xdr-platform` a partir do Active Directory, sem abrir permissao excessiva.

## O que pedir para a equipe de AD

### 1. Conta de servico somente leitura

Solicitar uma conta dedicada, por exemplo:

- `svc_xdr_ldap@PPIRATINI.INTRA.RS.GOV.BR`

Requisitos:

- bind autenticado em `LDAPS`
- principal informado em formato `UPN`
  - exemplo: `svc_xdr_ldap@PPIRATINI.INTRA.RS.GOV.BR`
- leitura de `users`
- leitura de `groups`
- sem permissao de escrita
- sem delegacao administrativa
- senha gerenciada e rotacionavel

### 2. Escopo de leitura

Base de busca recomendada:

- `DC=PPIRATINI,DC=INTRA,DC=RS,DC=GOV,DC=BR`

Filtros previstos:

- usuarios:
  - `(&(objectCategory=person)(objectClass=user))`
- grupos:
  - `(objectClass=group)`

### 3. Transporte

Padrao definido:

- protocolo: `LDAPS`
- porta: `636`

### 4. Cadeia de certificados

Solicitar export da CA interna para formato PEM:

- `ACINTRARS Root`
- `ACINTRARS Subordinate 01`

Uso no app:

- `AD_LDAP_VERIFY_TLS=true`
- `AD_LDAP_CA_CERT_FILE=/app/certs/acintrars-ca.pem`

### 5. Lista de hosts liberados

Confirmar que o host de execucao do `xdr-platform` pode abrir conexao para:

- `ppiratiniocidc01.ppiratini.intra.rs.gov.br:636`
- `piratinipaedc01.ppiratini.intra.rs.gov.br:636`
- `piratinipaedc02.ppiratini.intra.rs.gov.br:636`

## Atributos que o coletor vai consultar

- `sAMAccountName`
- `userPrincipalName`
- `displayName`
- `mail`
- `distinguishedName`
- `adminCount`
- `lastLogonTimestamp`
- `pwdLastSet`
- `lockoutTime`
- `badPwdCount`
- `logonCount`
- `badPasswordTime`
- `accountExpires`
- `userAccountControl`
- `servicePrincipalName`
- `cn` para grupos

## Variaveis a preencher no `.env`

```bash
AD_LDAP_ENABLED=true
AD_LDAP_HOST=ppiratiniocidc01.ppiratini.intra.rs.gov.br
AD_LDAP_PORT=636
AD_LDAP_USE_SSL=true
AD_LDAP_VERIFY_TLS=true
AD_LDAP_CA_CERT_FILE=/app/certs/acintrars-ca.pem
AD_LDAP_TENANT=dtic
AD_LDAP_DOMAIN=PPIRATINI.INTRA.RS.GOV.BR
AD_LDAP_BASE_DN=DC=PPIRATINI,DC=INTRA,DC=RS,DC=GOV,DC=BR
AD_LDAP_BIND_USER=svc_xdr_ldap@PPIRATINI.INTRA.RS.GOV.BR
AD_LDAP_BIND_PASSWORD=...
```

## Validacao apos provisionamento

### Probe

```bash
cd /home/workbench/code/apps/xdr-platform
python3 laboratorio/scripts/ad_access_probe.py
```

Esperado:

- `user_search_ok=true`
- `group_search_ok=true`

### Sync

Reiniciar servicos:

```bash
cd /home/workbench/code/apps/xdr-platform
docker compose restart backend arq-worker
```

Resultado esperado:

- `xdr_identity.dn` preenchido
- `last_logon_timestamp`, `bad_pwd_count`, `lockout_time`, `pwd_last_set` preenchidos
- telas de `Identidade e Acesso` saem de `0%` de cobertura AD
