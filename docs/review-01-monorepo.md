# Entrega 1 — reorganização

Base: `e84c377` (`main`). A inspecção inicial encontrou o Git limpo: nenhuma alteração tracked ou untracked pendente. `.git`, `docs/` e `skills/` permanecem na raiz. Os ficheiros ignorados locais `DESIGN.md` e `TCHEKA_CONTEXT.md` foram preservados no lugar; dependências e artefactos web locais acompanham a web para `frontend/`.

## O que rever

1. `README.md`: comandos a partir da raiz e configuração Vercel a aprovar.
2. Movimentos de `src/`, `public/`, `index.html`, manifests npm/lock, configurações Vite/TypeScript e README anterior para `frontend/`.
3. `backend/README.md`: reserva de espaço, sem implementação.

O código, CSS, testes, dados simulados, dependências e lockfile da web não mudam. Os caminhos Vite, TypeScript e scripts npm já eram relativos à raiz da aplicação, que agora é `frontend/`. Não precisam de reescrita. O README anterior passa a ser a documentação detalhada da web; apenas as instruções de localização e os links para os recursos na raiz são ajustados.

## Validação

- Antes da mudança: 39 testes passam; build TypeScript/Vite passa.
- Depois da mudança: os mesmos 39 testes e o build passam em `frontend/`. SHA-256 de todos os ficheiros de aplicação movidos (excluindo os ajustes documentais do README) e de todos os artefactos em `dist/` idênticos aos da base.
- Preview local Vite validado em Brave/Playwright a 390 e 1440 px: selecção de ficheiro inteiramente fictício, análise, detalhes, histórico, pacotes e alternância de tema; sem erros JavaScript nem overflow horizontal nas páginas verificadas.
- O status GitHub `Vercel` da base está `success`, com [link para o painel](https://vercel.com/lukenyjizza1030-4615s-projects/tcheka/2gaa59GF6rNa8HJe5e3mWoCAysyu). Não foi possível abrir esse painel pela ferramenta web e não há URL de Preview desta branch. O Preview remoto da reorganização fica por validar após push/configuração aprovados.
- O ambiente fornece Node 25.6.1, fora do intervalo `engines` declarado; executar também em Node LTS compatível antes de produção.
- `npm test` precisa de sockets locais para o launcher `tsx`; foi executado fora da sandbox após o bloqueio inicial.
- Nenhum deploy de produção ou alteração das definições remotas é autorizado por esta entrega.

Para rever movimentos sem o ruído do conteúdo repetido, usar `git show --stat --find-renames` e `git show --find-renames` no commit da entrega 1. A entrega 2 acrescenta apenas `mobile/`.
