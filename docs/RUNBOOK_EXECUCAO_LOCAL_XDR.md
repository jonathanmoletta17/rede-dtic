# Runbook de Execucao Local do XDR Platform

## Caminho valido de execucao

- Frontend: `xdr-platform/frontend`
- Backend: `xdr-platform/backend`
- Porta do frontend Vite: `5173`
- Porta publica do backend: `8099`
- Proxy HTTP no frontend: `/api -> http://localhost:8099`

## Subir o ambiente correto

### Backend

Executar a API do `xdr-platform/backend` de forma que ela fique acessivel em `http://localhost:8099`.

Com Docker Compose do projeto:

```bash
cd xdr-platform
docker compose up backend
```

## Frontend

Executar o Vite do `xdr-platform/frontend`:

```bash
cd xdr-platform/frontend
nvm use
npm install
npm run dev
```

O frontend deve abrir em `http://localhost:5173`.
Use Node 22 conforme o arquivo `.nvmrc` do frontend. Node 12 do sistema nao atende os requisitos de Vite/Vitest deste projeto.

## Verificacao operacional obrigatoria

Antes de validar qualquer mudanca na UI:

1. Abrir `http://localhost:5173`
2. Confirmar que a aplicacao exibida e o `XDR Platform`
3. Confirmar que as rotas do menu correspondem ao produto atual:
   - `/`
   - `/assets`
   - `/telemetry`
4. No DevTools > Network, confirmar requests para:
   - `/api/v1/dashboard`
   - `/api/v1/assets`
   - `/api/v1/telemetry/status`
5. Confirmar que esses requests estao sendo proxied pelo frontend Vite para `localhost:8099`

## O que nao usar

- Nao validar a UI em `localhost:3000` ou outra porta arbitraria
- Nao assumir que outro processo Vite aberto pertence ao `xdr-platform`
- Nao usar um build estatico antigo em `dist` como fonte de verdade para depuracao

## Regra de escopo do produto

- Telas de produto (`Command Center` e `Assets`) operam com:
  - inventario global/canonico
  - telemetria operacional `prod`
- Comparacao `lab/prod` fica restrita a `/telemetry`, que agora e pagina de diagnostico operacional
