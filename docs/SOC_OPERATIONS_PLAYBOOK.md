# SOC Console — Playbook Operacional v1

## O que a tela entrega
- Lista de alertas acionaveis com severidade, regra, ativo, usuario, sensor e evidencias.
- Estado operacional do ativo associado (`online/offline/no_telemetry`).
- Acao de resolucao com trilha mantida em `xdr_alert` + `xdr_event`.

## Como interpretar cada campo da linha
- `Severity`: impacto esperado da regra.
- `Title/Rule`: tipo de deteccao (ex.: IOC, brute force, heartbeat perdido).
- `User/Asset`: entidades correlacionadas no momento do disparo.
- `Status`: estado operacional do ativo pela regra de online (30 min).
- `Source/Sensor`: origem da telemetria e coletor.
- `Evidence`: IDs de eventos usados como trilha tecnica.
- `Timestamp`: momento de criacao do alerta.

## Procedimento por tipo de regra
### IOC Communication
- Esperado: conexao para destino marcado como suspeito.
- Acao: validar ativo, usuario e destino; abrir incidente se destino for confirmado malicioso.
- Resolucao: somente apos bloqueio/contencao e verificacao de recorrencia.

### Endpoint sem telemetria
- Esperado: heartbeat endpoint ausente por mais de 45 minutos.
- Acao: verificar agente, conectividade e status do host.
- Resolucao: apos retorno de heartbeat estavel.

### Brute force + success / Failed logon spike
- Esperado: padrao de tentativas falhas com risco de comprometimento.
- Acao: verificar conta, origem de logon, reset de credencial e MFA conforme politica.
- Resolucao: apos mitigacao e ausencia de nova recorrencia.

## Politica de dados
- Default operacional: ambiente `prod`, alertas pendentes.
- Para auditoria/lab: habilitar explicitamente `include_resolved=true` e ambiente apropriado.
- Dados de teste nao devem ser misturados sem marcacao de ambiente.

## Sinais de inconsistencia a monitorar
- Card de pendentes diferente da lista default.
- `identity_tenant` divergente do tenant do evento telemetrico.
- Alertas sem `evidence_refs` em regras que dependem de evento.
- Crescimento de `total_error` com `last_success_at` antigo.
