# Tcheka

Monorepo do Tcheka, plataforma angolana de apoio à análise de comprovativos bancários.

| Pasta | Finalidade |
| --- | --- |
| [`frontend/`](frontend/README.md) | Web existente: React, TypeScript e Vite; dados e serviços de demonstração locais. |
| `mobile/` | Aplicação Flutter, com Android como primeiro alvo (entrega 2). |
| [`backend/`](backend/README.md) | Espaço reservado para a futura API comum. |

O histórico Git permanece na raiz. Cada aplicação gere as suas dependências; não é necessário Nx, Turborepo nem um workspace npm para este conjunto de tecnologias.

## Web local

Requer Node.js 24.15+ ou 22.22.2+ (ver `frontend/package.json`).

```sh
cd frontend
npm ci
npm run dev
```

Verificações, a partir da raiz:

```sh
npm --prefix frontend test
npm --prefix frontend run build
```

O Vite serve normalmente em http://localhost:5173. A versão estática é gerada em `frontend/dist/`. Os comandos e caminhos do README da web são relativos a `frontend/`.

## Vercel

Antes de publicar esta reorganização, ajustar **Root Directory = `frontend`** nas definições do projecto Vercel existente. Rever os overrides: framework **Vite**, instalação **`npm ci`**, build **`npm run build`**, output **`dist`**; todos relativos a `frontend/`. Não usar `frontend/dist` como output com esse Root Directory.

O repositório não contém `vercel.json`, `.vercel/` nem workflows de deploy. A ligação Git/Vercel e os overrides remotos não podem ser deduzidos dos ficheiros locais. O Root Directory é uma definição do projecto, não uma chave de `vercel.json`: [documentação Vercel](https://vercel.com/docs/monorepos).

Validar um Preview da branch de revisão depois de aprovar a configuração. Confirmar análise, histórico, pacotes e tema. A aplicação mantém rotas por hash, pelo que esta mudança não requer rewrites de rotas. A alteração remota de configuração e o deploy de produção ficam sob revisão do responsável; esta tarefa não faz merge nem publica produção.

## Revisão por entregas

- Entrega 1: [`docs/review-01-monorepo.md`](docs/review-01-monorepo.md), esta documentação e os movimentos para `frontend/`.
- Entrega 2: implementação e instruções em `mobile/`.

`docs/` e `skills/` continuam na raiz como recursos do repositório. Os ficheiros locais ignorados de contexto/design são preservados.
