# AD Value Layer Validation - 2026-03-17

## Scope
This round converted the existing AD sync into visible product value without writing to AD or GLPI.
Only xdr_db remained writable.

## Backend changes
- metrics/data-quality now exposes:
  - AD sync status, mode, last sync timestamp and age
  - disabled identities, locked identities and service accounts
  - top users by adPwdCount
  - top organizational units derived from AD DN
- dashboard now surfaces AD sync freshness for Command Center.
- identities/{username}/full-profile now keeps and returns AD fields already present in xdr_identity:
  - email
  - ad_pwd_count
  - logon_count
  - pwd_last_set
  - ad_password_time
  - ccount_expires
  - password_expiry
  - lockout_time
  - context_details

## Frontend changes
- Command Center
  - shows AD sync status, mode, last sync and age
- Cobertura
  - shows AD sync KPI and identity quality details
- Identidade e Acesso
  - shows sync AD panel
  - shows top users with password errors
  - shows top OUs
  - shows counts for disabled, locked and service accounts
- Identity Detail
  - shows AD attributes and authentication timeline summary
  - shows per-context detail for DTIC/SIS

## Test results
- Backend: 13 passed
- Frontend: 5 passed
- Frontend build: success with Node 22 via NVM

## Runtime validation
Validated on the served app:
- http://localhost:5173/
- http://localhost:5173/coverage
- http://localhost:5173/identities
- http://localhost:5173/identities/monise-follmann

Validated API responses:
- GET /api/v1/dashboard
- GET /api/v1/metrics/data-quality
- GET /api/v1/identities/monise-follmann/full-profile

## Live values observed
- AD sync status: healthy
- AD sync mode: manual-run
- AD last sync: 2026-03-17T18:23:25.430423Z
- AD sync age at validation: ~40 min
- Canonical identities: 1462
- AD coverage: 53.3%
- Identities with adPwdCount > 0: 32
- Disabled identities: 80
- Locked identities: 23
- Service accounts: 3

Top password error users at validation:
1. monise-follmann - 20
2. everson-deantoni - 5
3. 	hiarles-dutra - 3

Top OUs at validation:
1. CM / DEFESA CIVIL - 110
2. INATIVOS - 40
3. CC / GABINETE - 29

## Notes
- A manual one-shot AD refresh was attempted again after the value-layer changes, but the local WSL path had an intermittent network/runtime failure.
- That retry was not required to validate product correctness because the active dataset already reflected the expected AD fields and metrics after the backend/frontend rollout.
- Automatic AD scheduling remains disabled. No personal credential was persisted.
