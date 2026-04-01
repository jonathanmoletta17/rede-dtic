# Estudo de Coleta de Identidade, Sessao e Comportamento de Rede

Data: `2026-03-18`

## 1. Objetivo

Responder, com base em documentacao oficial e tecnologia disponivel hoje, como coletar de forma consistente e performatica:

- erros de senha e falhas de autenticacao
- tempo logado e duracao de sessao
- tempo inativo
- lock/unlock
- autenticacao Kerberos e NTLM
- associacao usuario -> endpoint -> IP
- comportamento de rede por usuario
- contexto de VPN/RADIUS e servicos cloud

## 2. Conclusao executiva

Nao existe uma unica fonte que entregue tudo com precisao.

A arquitetura mais completa e consistente para o `xdr-platform` e uma malha em quatro planos:

1. `Plano de autenticacao AD/Windows`
   - fonte primaria para sucesso/falha de logon, lockout, Kerberos e NTLM
   - tecnologia recomendada: `WEF/WEC` ou `Winlogbeat/Elastic Agent` nos controladores de dominio e servidores criticos

2. `Plano de sessao de endpoint`
   - fonte primaria para usuario logado, lock/unlock, inicio/fim de sessao e idle real
   - tecnologia recomendada: agente leve no endpoint
   - para idle real, precisa de coleta local por sessao; AD/DC nao resolve isso sozinho

3. `Plano de rede`
   - fonte primaria para comportamento de rede, IP, DNS, DHCP, fluxos, RDP, SMB, VPN/RADIUS
   - tecnologia recomendada: manter `DNS + DHCP + flow`, adicionar `NPS/RADIUS` e, quando possivel, `Zeek` ou `IPFIX/NetFlow` enriquecido

4. `Plano cloud identity`
   - fonte complementar para Microsoft Entra, SaaS e autenticacao fora do AD classico
   - tecnologia recomendada: `Microsoft Entra sign-in logs`

## 3. O que cada pergunta precisa como fonte

### 3.1 Erro de senha

Melhores fontes:

- `4625` no host onde a tentativa falhou
- `4771` no DC para falha Kerberos de pre-auth
- `4776` no DC para validacao NTLM
- `4740` para lockout
- `badPwdCount` e `lockoutTime` apenas como contexto auxiliar

Leitura tecnica:

- `badPwdCount` nao e confiavel como fonte central primaria, porque e atualizado a cada senha ruim, mas nao e replicado entre controladores de dominio.
- `4740 + 4771 + 4776 + 4625` e a trilha operacional correta.

### 3.2 Tempo logado

Melhores fontes:

- `4624` para inicio de sessao
- `4634` para encerramento real da sessao
- `4647` para logoff iniciado pelo usuario
- eventos de RDS para connect/reconnect/disconnect quando a sessao e remota

Regra:

- `tempo_logado = logoff/disconnect - logon`
- quando nao houver logoff, a sessao deve ficar `aberta` e ser fechada por timeout operacional, nao por suposicao

### 3.3 Tempo inativo

Melhores fontes:

- `query user` em hosts RDS/Terminal Server
- `GetLastInputInfo` em agente local por sessao

Restricao importante:

- `GetLastInputInfo` e sessao-especifico; nao e uma fonte central de dominio
- AD, DC e WEF nao entregam idle real do desktop do usuario

Conclusao:

- `tempo_inativo` exige coleta local no endpoint ou no session host
- nao deve ser prometido pelo produto se houver apenas DC logs

### 3.4 Lock / Unlock

Melhores fontes:

- `4800` workstation locked
- `4801` workstation unlocked

Observacao:

- isso ajuda muito a explicar "usuario ficou logado, mas parado" versus "usuario encerrou sessao"

### 3.5 Usuario -> endpoint -> IP

Melhores fontes:

- autenticacao AD/Windows
- DHCP
- DNS
- NPS/RADIUS/VPN
- flow/NetFlow/IPFIX/Zeek

Regra:

- identidade sem IP e incompleta
- IP sem identidade e observacao de rede
- a correlacao correta exige timeline por janela, nao join estatico

## 4. Fontes e tecnologias avaliadas

## 4.1 Windows Event Forwarding / Windows Event Collector

### O que entrega bem

- autenticacao Windows e AD
- lockout
- logon/logoff
- lock/unlock
- RDP e eventos operacionais do Windows
- baseline de alta escala com baixo overhead

### Pontos fortes

- nativo do Windows
- sem agente adicional nos hosts
- bookmark e retomada de envio
- muito bom para DCs e servidores

### Limitacoes

- nao resolve idle real de desktop
- governanca de subscriptions precisa ser bem feita
- Event Viewer do WEC degrada em escala muito alta, exigindo `wecutil`

### Leitura

- melhor opcao para `auth core` quando o foco e Windows/AD
- para o `xdr-platform`, eu recomendaria `WEF source-initiated` como baseline de dominios Windows, com filtro enxuto de eventos de identidade

## 4.2 Winlogbeat / Elastic Agent

### O que entrega bem

- leitura de qualquer canal de event log via API do Windows
- persistencia de posicao de leitura
- entrega agent-based mais simples de operar por host

### Pontos fortes

- bom quando voce quer ler canais especificos e mandar para pipeline externo
- encaixa bem quando o destino e OpenSearch/Elastic-like

### Limitacoes

- mais agente para administrar
- custo operacional maior que WEF em ambientes muito Windows-centric
- ainda nao resolve idle real sozinho

### Leitura

- excelente alternativa quando voce nao quer depender de WEC, ou quando quer shipper por host
- eu usaria em estacoes e servidores fora do AD core, ou quando o pipeline final do produto quiser padronizar por agente

## 4.3 Defender for Identity

### O que entrega bem

- deteccao rica em cima de eventos AD
- validacao e health do auditoria Windows
- NTLM, directory changes, service install, grupos, etc

### Pontos fortes

- semantica mais rica para identidade
- documentacao oficial lista exatamente os eventos exigidos
- ajuda a validar se a auditoria esta completa

### Limitacoes

- nao substitui idle local
- nao e a resposta universal para endpoint session state
- standalone sensor nao cobre ETW necessario para algumas deteccoes

### Leitura

- excelente referencia de quais eventos valem a pena coletar
- mesmo que nao adotemos o produto, a lista de eventos exigidos e um bom contrato de ingestao

## 4.4 LDAP / atributos AD

### O que entrega bem

- estado da conta
- propriedades persistidas do usuario
- alguns sinais de atividade e lockout

### Limitacoes criticas

- `lastLogon` nao e replicado; para verdade exata precisa consultar todos os DCs
- `lastLogonTimestamp` e replicado com atraso; nao serve como telemetria de tempo real
- `badPwdCount` nao e replicado
- `lockoutTime` precisa ser interpretado junto com `lockoutDuration`

### Leitura

- usar LDAP como camada de contexto e enriquecimento, nunca como trilha principal de autenticacao em tempo real

## 4.5 query user / GetLastInputInfo

### O que entrega bem

- usuario logado
- estado da sessao
- idle time
- hora de logon no session host

### Limitacoes criticas

- `query user` e focado em session host / RDS
- `GetLastInputInfo` e valido so para a sessao que invoca a funcao
- logo, para idle completo por endpoint, precisa de agente local por sessao

### Leitura

- para `tempo inativo`, esta e a unica rota realmente confiavel no Windows tradicional
- isso indica necessidade de um coletor de endpoint, nao apenas logs centralizados

## 4.6 NPS / RADIUS / VPN

### O que entrega bem

- username
- FQ username
- client IP
- authentication type
- accounting de sessao
- mapeamento remoto usuario -> IP em acessos de rede autenticados

### Pontos fortes

- muito valioso para Wi-Fi corporativo, 802.1X, NAC e VPN
- fecha lacuna de "de qual IP esse usuario veio"

### Leitura

- para comportamento de rede por usuario, esta e uma das melhores fontes quando existe autenticacao de acesso de rede
- eu colocaria isso como prioridade alta se a rede usa NPS/Radius

## 4.7 DNS e DHCP no Windows Server

### O que entrega bem

- DNS: atividade de resolucao
- DHCP: lease, renovacao, associacao IP/MAC/host

### Pontos fortes

- DHCP audit log habilitado por padrao
- DNS audit log com baixo impacto
- DNS analytic log pode ser muito rico

### Limitacoes

- DNS analytic log deve ser ligado com criterio em ambientes de QPS muito alto
- isso nao autentica usuario sozinho; precisa ser correlacionado

### Leitura

- o `xdr-platform` ja tem `dns`, `dhcp` e `flow`; isso deve continuar como plano de rede baseline

## 4.8 Zeek

### O que entrega bem

- `conn.log`: conexoes TCP/UDP/ICMP
- `dns.log`: atividade DNS
- `dhcp.log`: leases DHCP
- SMB, Kerberos, NTLM, RDP e varios outros protocolos

### Pontos fortes

- visibilidade profunda de comportamento de rede
- muito superior a depender apenas de firewall log quando o objetivo e investigacao

### Limitacoes

- nao entrega identidade humana sozinho
- exige ponto de observacao de rede adequado

### Leitura

- melhor camada de rede profunda para o produto se quisermos subir o nivel de deteccao e timeline lateral

## 5. Melhor combinacao para completude + performance

## 5.1 Recomendacao principal para o nosso ambiente

### Camada 1 - Auth Core

- `WEF/WEC` nos controladores de dominio
- eventos principais:
  - `4624`
  - `4625`
  - `4634`
  - `4647`
  - `4740`
  - `4768`
  - `4771`
  - `4776`
  - `4800`
  - `4801`

Motivo:

- melhor relacao entre cobertura, performance e consistencia

### Camada 2 - Endpoint Session Agent

- agente local leve para:
  - usuario logado
  - sessao ativa/desconectada
  - idle por sessao
  - lock/unlock complementar
  - mapeamento local usuario -> host -> horario

Implementacoes possiveis:

- `osquery` para estado e contexto
- coletor proprio Windows para `GetLastInputInfo`
- ou agente consolidado tipo `Elastic Agent` se quisermos unificar shipping

Motivo:

- sem isso, o produto nao consegue afirmar `tempo inativo` com honestidade

### Camada 3 - Network Identity Binding

- `NPS/RADIUS` para Wi-Fi/VPN/802.1X
- `DHCP` para IP/MAC/hostname
- `DNS` para resolucao
- `flow` / `NetFlow/IPFIX`
- opcional forte: `Zeek`

Motivo:

- isso fecha o elo entre identidade e comportamento na rede

### Camada 4 - Cloud Identity

- `Microsoft Entra sign-in logs`

Motivo:

- cobre autenticacoes interativas e nao interativas fora do AD on-prem

## 5.2 O que eu evitaria como fonte primaria

- polling LDAP puro para telemetria em tempo real
- WMI remoto pesado para descobrir sessao de usuario em massa
- prometer idle time baseado so em DC logs
- prometer duracao de sessao sem correlacao `4624` <-> `4634/4647`

## 6. O que cada tecnologia responde melhor

| Pergunta | Melhor fonte |
|---|---|
| senha errada | 4625, 4771, 4776 |
| conta bloqueada | 4740 + lockoutTime |
| hora do logon | 4624 |
| hora do logoff | 4634 / 4647 |
| lock/unlock | 4800 / 4801 |
| idle real | endpoint agent + GetLastInputInfo / query user |
| usuario conectado via RDP | 4624 + RDS session events + query user |
| usuario em VPN/Wi-Fi corporativo | NPS/RADIUS |
| IP/MAC/hostname atual | DHCP |
| comportamento DNS | DNS logs |
| comportamento de fluxo | flow / NetFlow / Zeek conn.log |
| comportamento SMB/Kerberos/NTLM na rede | Zeek |

## 7. Recomendacao de implementacao para o xdr-platform

## Fase 1

- adicionar ingestao `auth_windows` com foco em:
  - 4624
  - 4625
  - 4634
  - 4647
  - 4740
  - 4768
  - 4771
  - 4776
  - 4800
  - 4801

- criar modelos canonicos:
  - `xdr_identity_auth_event`
  - `xdr_identity_session`
  - `xdr_identity_lockout`

## Fase 2

- adicionar `NPS/RADIUS`
- enriquecer timeline com:
  - client IP
  - NAS
  - auth type
  - accounting start/stop

## Fase 3

- adicionar endpoint collector para idle e sessao local

## Fase 4

- opcional forte: `Zeek`
- cruzar `conn.log`, `dns.log`, `dhcp.log`, `kerberos.log`, `ntlm.log`, `rdp.log`

## 8. Implicacoes de produto

Com esse estudo, a proxima tela de maior valor para o produto passa a ser:

1. `Falhas e Lockouts`
2. `User Timeline`
3. depois `Endpoint Posture / Sessao`

Motivo:

- com os eventos acima, essas telas ficam honestas e acionaveis muito antes de uma ambicao maior de UEBA.

## 9. Referencias

- [WEF for intrusion detection](https://learn.microsoft.com/en-us/windows/security/operating-system-security/device-management/use-windows-event-forwarding-to-assist-in-intrusion-detection)
- [WEC source-initiated subscriptions](https://learn.microsoft.com/en-us/windows/win32/wec/creating-a-source-initiated-subscription)
- [wecutil](https://learn.microsoft.com/en-us/windows/win32/wec/wecutil)
- [Defender for Identity: event collection overview](https://learn.microsoft.com/en-us/defender-for-identity/deploy/event-collection-overview)
- [Defender for Identity: configure Windows event auditing](https://learn.microsoft.com/en-us/defender-for-identity/deploy/configure-windows-event-collection)
- [Microsoft Entra sign-in logs](https://learn.microsoft.com/en-us/entra/identity/monitoring-health/concept-sign-ins)
- [Microsoft Entra monitoring and health](https://learn.microsoft.com/en-us/entra/identity/monitoring-health/overview-monitoring-health)
- [4625 failed logon](https://learn.microsoft.com/en-us/previous-versions/windows/it-pro/windows-10/security/threat-protection/auditing/event-4625)
- [4634 logged off](https://learn.microsoft.com/en-us/previous-versions/windows/it-pro/windows-10/security/threat-protection/auditing/event-4634)
- [4647 user initiated logoff](https://learn.microsoft.com/en-us/previous-versions/windows/it-pro/windows-10/security/threat-protection/auditing/event-4647)
- [4740 account locked out](https://learn.microsoft.com/en-us/previous-versions/windows/it-pro/windows-10/security/threat-protection/auditing/event-4740)
- [4768 Kerberos TGT requested](https://learn.microsoft.com/en-us/previous-versions/windows/it-pro/windows-10/security/threat-protection/auditing/event-4768)
- [4771 Kerberos pre-authentication failed](https://learn.microsoft.com/en-us/windows/security/threat-protection/auditing/event-4771)
- [4776 NTLM credential validation](https://learn.microsoft.com/en-us/previous-versions/windows/it-pro/windows-10/security/threat-protection/auditing/event-4776)
- [4800 workstation locked](https://learn.microsoft.com/en-us/previous-versions/windows/it-pro/windows-10/security/threat-protection/auditing/event-4800)
- [4801 workstation unlocked](https://learn.microsoft.com/en-us/previous-versions/windows/it-pro/windows-10/security/threat-protection/auditing/event-4801)
- [query user](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/query-user)
- [GetLastInputInfo](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getlastinputinfo)
- [AD attribute lastLogon](https://learn.microsoft.com/en-us/windows/win32/adschema/a-lastlogon)
- [AD attribute lastLogonTimestamp](https://learn.microsoft.com/en-us/windows/win32/adschema/a-lastlogontimestamp)
- [AD attribute badPwdCount](https://learn.microsoft.com/en-us/windows/win32/adschema/a-badpwdcount)
- [AD attribute lockoutTime](https://learn.microsoft.com/en-us/windows/win32/adschema/a-lockouttime)
- [NPS user data collection](https://learn.microsoft.com/en-us/windows-server/networking/technologies/nps/nps-data-collection)
- [NPS accounting](https://learn.microsoft.com/en-us/windows-server/networking/technologies/nps/nps-accounting-configure)
- [DHCP server events](https://learn.microsoft.com/en-us/windows-server/networking/technologies/dhcp/dhcp-server-events)
- [DNS logging and diagnostics](https://learn.microsoft.com/en-us/windows-server/networking/dns/dns-logging-and-diagnostics)
- [Zeek log files](https://docs.zeek.org/en/master/reference/zeekscript/log-files.html)
- [Winlogbeat](https://www.elastic.co/docs/reference/beats/winlogbeat)
