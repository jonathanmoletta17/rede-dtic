# AD Access Readiness - 2026-03-17

## Resultado desta rodada

Foi possivel provar, a partir do ambiente atual, que o problema central de acesso ao AD nao e rede.

O que foi comprovado:

- o host atual resolve dentro do dominio `PPIRATINI.INTRA.RS.GOV.BR`
- os SRV records de AD existem e apontam para domain controllers validos
- os domain controllers respondem em:
  - `389` LDAP
  - `636` LDAPS
  - `3268` Global Catalog
  - `3269` Global Catalog SSL
- `LDAPS` responde com certificado interno valido para o host consultado
- `rootDSE` pode ser lido anonimamente
- busca de usuarios/grupos abaixo do `defaultNamingContext` exige bind autenticado

## Evidencia coletada

### Dominio atual do ambiente

- hostname FQDN observado:
  - `CC-PC-WS1655948.PPIRATINI.INTRA.RS.GOV.BR`
- `/etc/resolv.conf`:
  - `search PPIRATINI.INTRA.RS.GOV.BR`
  - `nameserver 10.255.255.254`

### Domain controllers descobertos por SRV

Consulta:

```bash
nslookup -type=SRV _ldap._tcp.dc._msdcs.PPIRATINI.INTRA.RS.GOV.BR
```

Retorno observado:

- `ppiratiniocidc01.ppiratini.intra.rs.gov.br`
- `piratinipaedc01.ppiratini.intra.rs.gov.br`
- `piratinipaedc02.ppiratini.intra.rs.gov.br`

### RootDSE

Leitura observada via `LDAPS`:

- `defaultNamingContext=DC=PPIRATINI,DC=INTRA,DC=RS,DC=GOV,DC=BR`
- `configurationNamingContext=CN=Configuration,DC=INTRA,DC=RS,DC=GOV,DC=BR`
- `rootDomainNamingContext=DC=INTRA,DC=RS,DC=GOV,DC=BR`
- `supportedLDAPVersion=2,3`

### Certificado LDAPS

Servidor testado:

- `ppiratiniocidc01.ppiratini.intra.rs.gov.br:636`

Observado:

- CN do certificado:
  - `PPIRATINIOCIDC01.PPIRATINI.INTRA.RS.GOV.BR`
- emissor:
  - `CN = ACINTRARS Subordinate 01`
- cadeia publicada:
  - `ACINTRARS Subordinate 01`
  - `ACINTRARS Root`

### Limite encontrado

Bind anonimo:

- funciona para `rootDSE`
- nao sustenta subtree search em usuarios/grupos

Erro observado em busca de usuarios sem credencial:

```text
operationsError: In order to perform this operation a successful bind must be completed on the connection
```

## Decisao tecnica

O caminho correto para a coleta do AD neste ambiente e:

1. `LDAPS` em `636`
2. conta de servico somente leitura
3. bind simples autenticado
4. `base DN = DC=PPIRATINI,DC=INTRA,DC=RS,DC=GOV,DC=BR`

## O que falta para a coleta real

### Obrigatorio

- `AD_LDAP_BIND_USER`
- `AD_LDAP_BIND_PASSWORD`

### Recomendado

- exportar a cadeia interna para arquivo e ativar:
  - `AD_LDAP_VERIFY_TLS=true`
  - `AD_LDAP_CA_CERT_FILE=/caminho/para/ca.pem`

## Scaffold implementado no repositório

### Backend

- servico LDAP:
  - `/home/workbench/code/apps/xdr-platform/backend/app/services/ad_ldap_service.py`
- job real de sincronizacao:
  - `/home/workbench/code/apps/xdr-platform/backend/app/workers/arq_worker.py`
- scheduler:
  - `/home/workbench/code/apps/xdr-platform/backend/app/workers/scheduler.py`
- settings:
  - `/home/workbench/code/apps/xdr-platform/backend/app/config.py`
- dependencia:
  - `/home/workbench/code/apps/xdr-platform/backend/requirements.txt`

### LAB

- probe de acesso:
  - `/home/workbench/code/apps/xdr-platform/laboratorio/scripts/ad_access_probe.py`
- README da PoC:
  - `/home/workbench/code/apps/xdr-platform/laboratorio/pocs/08-ad-ldap-access/README.md`

## Como rodar agora

### 1. Probe de acesso

```bash
cd /home/workbench/code/apps/xdr-platform
python3 laboratorio/scripts/ad_access_probe.py
```

### 2. Sync real quando a credencial existir

Definir no `.env`:

```bash
AD_LDAP_ENABLED=true
AD_LDAP_HOST=ppiratiniocidc01.ppiratini.intra.rs.gov.br
AD_LDAP_PORT=636
AD_LDAP_USE_SSL=true
AD_LDAP_VERIFY_TLS=false
AD_LDAP_TENANT=dtic
AD_LDAP_BASE_DN=DC=PPIRATINI,DC=INTRA,DC=RS,DC=GOV,DC=BR
AD_LDAP_BIND_USER=svc_xdr_ldap@PPIRATINI.INTRA.RS.GOV.BR
AD_LDAP_BIND_PASSWORD=...
```

Depois:

```bash
cd /home/workbench/code/apps/xdr-platform
docker compose restart backend arq-worker
```

## Fontes oficiais consultadas

- Microsoft Learn - LDAPS / certificados:
  - https://learn.microsoft.com/en-us/troubleshoot/windows-server/active-directory/enable-ldap-over-ssl-3rd-certification-authority
- Microsoft ADSchema - `lastLogonTimestamp`:
  - https://learn.microsoft.com/en-us/windows/win32/adschema/a-lastlogontimestamp
- Microsoft ADSchema - `badPwdCount`:
  - https://learn.microsoft.com/en-us/windows/win32/adschema/a-badpwdcount
- Microsoft ADSchema - `lockoutTime`:
  - https://learn.microsoft.com/en-us/windows/win32/adschema/a-lockouttime
- Microsoft ADSchema - `userAccountControl`:
  - https://learn.microsoft.com/en-us/windows/win32/adschema/a-useraccountcontrol
- ldap3 docs:
  - https://ldap3.readthedocs.io/
