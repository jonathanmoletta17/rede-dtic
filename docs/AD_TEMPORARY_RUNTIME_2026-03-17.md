# AD Temporary Runtime - 2026-03-17

## Decision
Until a dedicated read-only AD account is available, the runtime is temporarily using the previously provided credentials to keep LDAP sync operational.

## Guardrails
- No writes to AD
- No writes to GLPI databases
- Only xdr_db remains writable
- Credentials were isolated in .env.ad-temporary
- .env.ad-temporary is ignored by .gitignore

## Runtime wiring
- docker-compose.yml
  - ackend now loads .env + .env.ad-temporary
  - rq-worker now loads .env + .env.ad-temporary
- AD_LDAP_ENABLED=true
- AD_LDAP_INTERVAL_SECONDS=14400

## Validation
Runtime validation confirmed:
- backend sees AD_LDAP_ENABLED=true
- arq-worker sees AD_LDAP_ENABLED=true
- direct worker execution of un_ldap_sync completed successfully
- scheduler is running with ldap_sync_tick registered
- API now reports:
  - d_sync_mode=scheduled
  - d_sync_status=healthy
  - d_last_sync_at=2026-03-17T19:32:47.385590Z
  - d_sync_age_minutes~0-1
- UI now shows the same state on Command Center and Identidade e Acesso

## Live sync result used for validation
- users_seen: 779
- users_updated: 779
- groups_seen: 418
- groups_updated: 418
- repair_stats: all zero

## Residual risk
This remains a temporary operating mode because the runtime depends on a non-dedicated credential. When the read-only account is provisioned, replace .env.ad-temporary and keep the same runtime path.
