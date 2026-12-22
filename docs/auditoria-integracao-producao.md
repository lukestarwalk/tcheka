# Tcheka — integração web e preparação para produção

22 de Dezembro de 2026 · [main em 7d8fafe](https://github.com/lukestarwalk/tcheka/commit/7d8fafe2d7fd6b39565099ee75bab26b6b608dd7) · O código local versionado coincide com a branch remota.

**Recomendação — avançar para homologação com dados fictícios. Adiar a abertura a comprovativos reais.** A API já existe, mas o frontend não chama as rotas `/v1`. A publicação deste commit na Vercel falhou. Mesmo com a ligação feita, a configuração fornecida ainda não reconhece modelos bancários reais.

O ficheiro `~/.nvm/PROJECT_CHARTER.md` trata da governação do nvm. Para o Tcheka, foram usados [ESTADO.md](../backend/ESTADO.md), os ficheiros locais `AGENTS.md` e `PROGRESS.md`, o código e os resultados do GitHub. Os README divergem sobre a integração. O da raiz ainda chama à API um espaço reservado e o do backend já indica utilização pela web.

## 1. O que funciona e o que falta ligar

| Percurso | Comportamento actual | Trabalho necessário |
| --- | --- | --- |
| QR público | O [verificador](../frontend/src/qr/verify.ts) consulta `/padrao/issuer.json` e compara seis campos no navegador. Só aceita o modelo de uma página, 540 × 800 pontos, até 5 MB. | Servir um registo público de emissores e adaptar a leitura dos campos visíveis a cada modelo suportado. Manter o PDF no navegador, sem conta nem débito. |
| Outros ficheiros | [App.tsx](../frontend/src/App.tsx#L305) encaminha todos os PDFs para o QR. Nos restantes ficheiros, espera três segundos, [regista metadados](../frontend/src/domain.ts#L125) e desconta um crédito local. | Criar uma opção explícita de análise pelo comerciante, incluindo PDFs. Informar antes do envio. Retirar a simulação deste percurso. |
| Comerciante | A API tem autenticação, operadores, contas, fila, análise, histórico, alertas, denúncias e contestações. | Implementar sessão e envio na web, acompanhar o processamento e apresentar dados do servidor. Integrar os restantes ecrãs conforme o âmbito do piloto. |
| Pacotes | O [saldo e o pagamento](../frontend/src/PackagesPage.tsx) são simulados no navegador. | Desactivar a venda no piloto gratuito. Para cobrar, implementar planos, saldo por conta, débitos sem duplicação e confirmação de pagamento no servidor. |

### Primeira entrega — registo público de emissores

1. Implementar `GET /v1/issuers` e registá-lo em [main.py](../backend/app/main.py). Usar [Bank e BankKey](../backend/app/models.py#L147) para devolver emissores activos, identificador, nome, `kid`, algoritmo, chave pública em PEM e validade. Definir como cadastrar, substituir e revogar chaves. Separar os emissores fictícios dos reais.
2. Substituir a leitura estática na web. Seleccionar por emissor e `kid`, actualizar o registo e distinguir falha de rede de erro do PDF. Uma chave desconhecida dá «Verificação inconclusiva». Aplicar a validade e a revogação no instante assinado, conforme o backend. Evitar recorrer à chave estática quando o registo falha.
3. Testar em homologação com `original.pdf`. Com a chave activa e os seis campos iguais, esperar «Comprovativo autêntico». Após actualizar o cliente, esperar «Assinatura inválida» se a revogação for anterior ou igual ao instante assinado e manter a assinatura válida se for posterior. Confirmar na rede que nenhum PDF foi transmitido.

**Actualização após a auditoria.** A web foi adaptada ao [TCK1 do backend](../backend/app/pipeline/checks/qr_signature.py), incluindo Ed25519, ES256 e as datas de validade da chave. Os [novos exemplos](../frontend/public/padrao/protocolo.txt) substituem o JWS. O registo de demonstração continua estático. A ligação HTTP à API e o fluxo de comerciante continuam pendentes.

### Segunda entrega — análise autenticada

| Etapa | Contrato e critério de aceitação |
| --- | --- |
| Sessão | Integrar `/v1/auth/register`, `login`, `refresh`, `logout` e `/v1/me`. Usar Bearer nas rotas protegidas. Testar renovação após expiração, saída e nova entrada. |
| Envio | Consultar `/v1/merchant/accounts`. Enviar `POST /v1/verifications` em multipart com `file`, opcionalmente `expected_amount` em cêntimos e `expected_account_id`. Limites por defeito de 10 MB, 3 páginas de PDF ou 25 milhões de píxeis em PNG/JPG. Tratar 401, 403, 413, 422 e 429. |
| Resultado | Ler o estado na resposta 202, que pode já conter um duplicado concluído. Consultar `GET /v1/verifications/{id}` enquanto estiver em `pending` ou `processing`. Parar em `done`, `unreadable` ou `failed`. Permitir retomar pelo ID após interrupção. |
| Histórico | Usar a lista paginada, detalhe, eliminação, registo PDF e alertas da [API](../backend/app/routers/verifications.py). Rever a pesquisa por nome do ficheiro, pois o servidor não guarda o nome original. Validar isolamento entre dois comerciantes. |

Apresentar o veredito e as razões. A API agrupa `consistent` e `issued_by_bank` em `clear`. Não converter `clear` directamente em «Comprovativo autêntico». Nenhum destes estados confirma a entrada do dinheiro na conta.

**Corrigir antes do piloto.** Por inspecção do [upload](../backend/app/routers/verifications.py#L210) e do [worker](../backend/app/pipeline/runner.py#L288), o reenvio no mesmo comerciante pode copiar o resultado anterior sem reavaliar o valor ou a conta esperada. O worker também pode substituir uma análise nova quando coincide a referência. Repetir o teste com o mesmo PDF e outro valor, depois com outra conta e, por fim, com outro PDF da mesma referência. Manter a ligação ao original e apresentar as divergências do pedido actual. Estes casos ainda precisam de reprodução com PostgreSQL.

## 2. Condições para abrir a produção

- [ ] **Publicação web.** Investigar a [falha na Vercel](https://vercel.com/lukenyjizza1030-4615s-projects/tcheka/3pfhEcSRD6Yo7JVQAFe7yQaXpxbg). Também falhou o [preview do PR 3](https://github.com/lukestarwalk/tcheka/pull/3#issuecomment-7877392662). Conferir `Root Directory = frontend`, Vite, `npm ci`, `npm run build`, saída `dist` e Node compatível com [package.json](../frontend/package.json). A causa exacta depende dos registos privados. A falha deste commit não demonstra indisponibilidade de uma versão anterior.
- [ ] **Ligação e sessão.** Preferir a mesma origem HTTPS para a web e `/v1`, com proxy para a API. Se houver origens distintas, configurar o endereço por ambiente, `CORS_ORIGINS` e pedidos com credenciais. Testar no domínio final. O [cookie de renovação](../backend/app/routers/auth.py#L96) usa `SameSite=Lax`, o que limita pedidos entre sites diferentes, mesmo com [credenciais incluídas](https://developer.mozilla.org/en-US/docs/Web/API/Fetch_API/Using_Fetch#including_credentials).
- [ ] **Infra-estrutura.** Preparar Caddy ou equivalente, HTTPS, `ENV=prod`, segredos separados, utilizador sem privilégios, PostgreSQL interno e documentação da API restrita. O [Compose actual](../backend/docker-compose.yml) publica 5432 e 8000. Testar a construção das imagens, migrações antes do arranque, armazenamento persistente partilhado pela API e worker, cópia de segurança, restauro e reversão de versão.
- [ ] **Operação e dados.** Vigiar fila, falhas e tempo de processamento. `/health` só consulta a base de dados. Testar recuperação do worker. Definir retenção e comunicar o que fica após eliminação. O [worker](../backend/app/worker.py) elimina ficheiros após 30 dias por defeito e mantém dados derivados. Restringir os campos devolvidos pela API para excluir os HMAC internos de IBAN presentes em [fields](../backend/app/pipeline/runner.py#L134).
- [ ] **Cobertura real.** O único [modelo fictício](../backend/tests/fixtures/templates/banco_ficticio.yaml) está nos testes. Sem modelo reconhecido o [motor](../backend/app/pipeline/runner.py#L274) classifica a análise normal como `unreadable`, salvo prioridade da reutilização. Para cada formato anunciado, validar amostras autorizadas, códigos BNA, referência, comissões, imposto, chaves e certificados aplicáveis. O plano prevê pelo menos 20 amostras por origem para Multicaixa Express, BAI, BFA, BIC e Atlântico. Começar por uma origem validada e medir o desempenho em amostras independentes. As [regras](../backend/config/rules.yaml) ainda indicam `calibrated: false`.
- [ ] **Qualidade.** Instalar Tesseract com português na integração contínua, medir precisão do OCR e falsos positivos e negativos. Automatizar testes web, PDFs, revogação e percurso completo com API, worker e PostgreSQL. As melhorias forenses de fontes em imagem, copy-move e grelha ELA continuam pendentes conforme [ESTADO.md](../backend/ESTADO.md).

## 3. Evidência recolhida

| Verificação | Resultado |
| --- | --- |
| Web local | Build concluído, vector de assinatura confirmado, Os 39 testes iniciais e os cinco novos testes TCK1 passaram. O comando `npm test` passou a usar `node --import tsx --test` para evitar o bloqueio na criação do canal IPC. Node 25.6.1 está fora da gama declarada. Usaram-se dependências instaladas porque a cache estava incompleta para `npm ci` offline. |
| Interoperabilidade TCK1 | O frontend verificou QR gerados em Python com Ed25519 e ES256. O código Python do backend recebeu o vector da web e os campos extraídos com `pdftotext` e o modelo de testes. Devolveu `QR_SIGNATURE_VALID` para o original e `QR_FIELDS_MISMATCH` para o valor alterado. Não se executou o worker completo. |
| Sete PDFs de demonstração | Ensaio em Node com o verificador transpilado, PDF.js para Node, canvas e registo local. Original autêntico, duas divergências, uma assinatura inválida e três inconclusivos. O navegador não arrancou neste ambiente. Falta o ensaio de ponta a ponta. |
| Backend | Ruff e formatação passaram localmente. No [GitHub Actions do mesmo commit](https://github.com/lukestarwalk/tcheka/actions/runs/50558861855/job/156004525835), migrações e `alembic check` passaram, 219 testes passaram e 3 de OCR foram saltados por falta de português no Tesseract. |
| Serviços locais | `docker compose config` válido com configuração temporária. Sem acesso ao serviço Docker nem às dependências Python pela rede, não foi possível repetir localmente a construção das imagens, o pytest ou o percurso API → worker → PostgreSQL. |
