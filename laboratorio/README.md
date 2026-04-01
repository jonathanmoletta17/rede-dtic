# Laboratorio de Coleta e Benchmark XDR (Somente Leitura)

Este diretorio isola estudos, evidencias e PoCs sem alterar o comportamento operacional em producao.

## Objetivo

- Coletar evidencias tecnicas repetiveis.
- Entender o que o XDR consegue coletar hoje.
- Medir o gap entre inventario canonico, telemetria operacional e descoberta real.
- Comparar tecnologias candidatas para AD, inventario, discovery e observabilidade.
- Preparar execucao de PoCs controladas sem misturar experimento com produto.

## Estrutura

- `scripts/collect_snapshot.ps1`: coleta snapshot read-only (API + banco), com timestamp.
- `evidencias/<timestamp>/`: saida JSON/CSV bruta de cada execucao.
- `relatorios/`: analises consolidadas com conclusoes e proximos passos.
- `pocs/`: benchmark tecnico, scorecards e roteiros de execucao por tecnologia.

## Snapshot baseline atual

- Baseline mais recente: `laboratorio/evidencias/20260317_132223`
- Relatorio baseline atual: `laboratorio/relatorios/RELATORIO_LAB_BASELINE_XDR_2026-03-17.md`
- Assessment consolidado: `docs/ASSESSMENT_XDR_PLATFORM_AD_DISCOVERY_2026-03-17.md`
- Stack alvo oficial: `docs/STACK_ALVO_E_DECISAO_TECNICA_XDR_2026-03-17.md`
- Desenho alvo do app: `docs/DESENHO_ALVO_APP_XDR_2026-03-17.md`
- Plano de execucao: `docs/PLANO_EXECUCAO_STACK_E_APP_XDR_2026-03-17.md`

## Execucao

```powershell
cd \\wsl.localhost\NVIDIA-Workbench\home\workbench\code\apps\xdr-platform
powershell -ExecutionPolicy Bypass -File laboratorio/scripts/collect_snapshot.ps1
```

Opcoes uteis:

```powershell
powershell -ExecutionPolicy Bypass -File laboratorio/scripts/collect_snapshot.ps1 `
  -Environment prod `
  -View operational `
  -ApiBase http://localhost:8099/api/v1
```

## Garantia de seguranca

O snapshot executa apenas:

- chamadas HTTP `GET`;
- consultas SQL `SELECT`;
- leitura de estado dos containers (`docker compose ps`).

Nao ha `UPDATE`, `INSERT`, `DELETE`, `ALTER`, `DROP` ou mudanca de configuracao.

## Trilha de PoCs

A trilha de laboratorio foi organizada por valor operacional:

1. `01-nmap-snmp-baseline`: baseline de descoberta L3/L4 e enriquecimento SNMP.
2. `02-glpi-agent-network-inventory`: reforco incremental do ecossistema GLPI.
3. `03-open-audit-agentless`: inventario agentless mais profundo para Windows/Linux/rede.
4. `04-netdisco-network-devices`: foco em switches, roteadores, APs e tabelas MAC/IP.
5. `05-wazuh-windows-events`: eventos AD/Windows, Sysmon e inventario de endpoint.
6. `06-osquery-endpoint-inventory`: inventario consultavel e telemetria de endpoint.
7. `07-zeek-suricata-ntopng`: telemetria passiva, IDS e visibilidade de fluxos.

Use primeiro `laboratorio/pocs/benchmark-matrix-2026-03-17.md` e `laboratorio/pocs/scorecard-template.md` antes de executar as rodadas.
