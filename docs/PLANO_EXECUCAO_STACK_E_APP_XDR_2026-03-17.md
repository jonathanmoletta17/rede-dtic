# Plano de Execucao Stack e App XDR 2026-03-17

Data: `2026-03-17`

## 1. Objetivo

Executar a transicao do estado atual para:

- stack alvo definida;
- app redesenhado por dominio operacional;
- dados com fonte de verdade e frescor controlados.

## 2. Waves

## Wave 0 - Freeze de contrato

Objetivo:

- parar deriva de escopo.

Entregas:

- stack alvo aprovada
- desenho do app aprovado
- kill list de placeholders
- definicao de fontes de verdade

Pre-condicoes:

- aprovar docs desta rodada

Done:

- nenhuma nova feature entra sem fonte primaria definida

## Wave 1 - Honestidade operacional

Objetivo:

- corrigir o produto para refletir a realidade dos dados atuais.

Acoes:

1. rebaixar narrativa de AD nas telas de identidade
2. expor degradacao de telemetria sem esconder fontes legadas offline
3. marcar/remover ativos de teste/manual da experiencia de produto
4. esconder features placeholder da navegacao
5. corrigir mojibake/encoding em strings do frontend

Validacao:

- UI nao promete AD sem AD
- `prod` degradado fica explicito

## Wave 2 - AD e Windows events

Objetivo:

- fechar a lacuna mais critica do produto.

Stack:

- coletor LDAP/AD state
- Wazuh
- Sysmon
- Windows event collection

Entregas:

- sync de identidade AD
- timeline de autenticacao por usuario
- lockout/failure dashboards

Validacao:

- `dn`, `mail`, `enabled`, `lastLogonTimestamp` preenchidos em >90% das contas ativas
- eventos `4624`, `4625`, `4740` chegando com latencia operacional

## Wave 3 - Inventory e discovery

Objetivo:

- sair da dependencia quase total de GLPI puro.

Stack:

- GLPI Agent
- Nmap baseline

Entregas:

- cobertura de inventario enriquecida
- ativos fora do GLPI identificados
- delta entre discovery e inventario na UI

Validacao:

- reducao material do bucket `unknown`
- aumento de ativos com atributos completos

## Wave 4 - Rede e topologia

Objetivo:

- fechar o mapa de rede real.

Stack:

- Netdisco
- ntopng
- Zeek
- Suricata

Entregas:

- dispositivos de rede autoritativos
- attachments MAC/VLAN/porta
- traffic and sensors dashboard

Validacao:

- topologia minima navegavel
- coverage por subnet/site/sensor

## Wave 5 - Correlacao canonica

Objetivo:

- eliminar modelo duplicado e juntar ativo, identidade, evento e ticket.

Acoes:

1. migrar dependencia da UI de `xdr_correlation` para modelo canonico final
2. preencher `asset_id` e `requester_identity_id` em tickets
3. normalizar buckets de chamados
4. construir regras de root cause

Validacao:

- `Asset 360` e `User Timeline` mostram tickets e eventos coerentes
- pagina de causa raiz entrega relacoes explicaveis

## Wave 6 - UX cutover

Objetivo:

- cortar a IA antiga e subir o app redesenhado.

Acoes:

1. nova navegacao
2. novas paginas por dominio
3. remover paginas legadas inutiles
4. congelar naming/copy oficial

Validacao:

- fluxos operacionais completos funcionando ponta a ponta

## 3. Ordem pratica de execucao

1. aprovar docs de stack e app
2. executar `Wave 1`
3. rodar PoC `05-wazuh-windows-events`
4. rodar PoCs `02-glpi-agent-network-inventory` e `03-open-audit-agentless`
5. decidir definitivo entre `GLPI Agent` e fallback `Open-AudIT`
6. rodar `04-netdisco-network-devices`
7. rodar `07-zeek-suricata-ntopng`
8. implementar contratos canonicos e cutover da UI

## 4. PoCs prioritarias

### P0

- `05-wazuh-windows-events`

Motivo:

- sem isso, o modulo de identidades continua sem base real.

### P1

- `02-glpi-agent-network-inventory`
- `03-open-audit-agentless`

Motivo:

- decidir a trilha de discovery/inventory com evidencias.

### P2

- `04-netdisco-network-devices`

Motivo:

- fechar rede e attachments.

### P3

- `07-zeek-suricata-ntopng`

Motivo:

- fechar telemetria de rede e deteccao.

## 5. Backlog de implementacao do app

### Backend

1. criar `ad_state_sync`
2. criar ingestao/event mapping Wazuh/Windows
3. criar ingestao de inventario GLPI Agent
4. criar ingestao Netdisco
5. consolidar eventos Zeek/Suricata/ntopng
6. unificar correlacao canonica
7. enriquecer tickets

### Frontend

1. corrigir copy e degradacao
2. criar `Coverage and Freshness`
3. criar `Identity Security`
4. criar `User Timeline`
5. criar `Endpoint Posture`
6. criar `Network Discovery`
7. criar `Network Devices`
8. criar `Incident Insights`
9. reestruturar `Diagnostics`

## 6. Gates de cutover

Nao cortar para o desenho novo sem:

1. AD state funcionando
2. eventos de autenticacao funcionando
3. trilha de inventario decidida
4. rede de infraestrutura com fonte definida
5. tickets correlacionados minimamente

## 7. Riscos

### Risco alto

- continuar construindo UI em cima de dado incompleto
- tentar operar muitas stacks novas sem governanca de contrato

### Risco medio

- duplicidade entre GLPI Agent e Open-AudIT
- excesso de complexidade em streaming antes de estabilizar a coleta

### Risco baixo

- manter `osquery` apenas como complemento posterior

## 8. Resultado esperado em 90 dias

Ao fim do plano:

- identidades deixam de ser ficticias e passam a ser AD-backed;
- assets deixam de depender quase só do GLPI;
- rede deixa de ser invisivel no nivel de infraestrutura;
- tickets passam a explicar impacto operacional;
- a UI deixa de ser um espelho de tabelas e vira um app orientado a decisao.

Esse e o plano oficial de execucao a partir deste assessment.
