# Tcheka — tarefas pendentes do backend

Revisão de 22/12/2026 · Base `7d8fafe` · [Estado anterior](ESTADO.md) · [Guia de testes](ComoTestarOBackEnd.md)

**Começar pelo registo público de emissores.** O frontend já segue o [protocolo TCK1 do backend](app/pipeline/checks/qr_signature.py) e ainda lê uma chave de demonstração estática. A primeira entrega deve permitir à web obter as chaves por HTTP e continuar a verificar o PDF no navegador, sem conta, upload ou consumo de créditos.

O percurso autenticado do comerciante já tem registo, login, renovação, contas, upload, fila, worker, histórico, alertas e contestações. As tarefas abaixo incidem sobre o que falta implementar ou validar. A equipa de frontend fica responsável por consumir as rotas e apresentar os resultados.

## 1. Desbloquear a integração web

### Registo público de emissores

- [ ] Criar `app/routers/issuers.py` com `GET /v1/issuers` sem autenticação. Registar o router em [app/main.py](app/main.py) e documentar a resposta no OpenAPI.
- [ ] Consultar [Bank e BankKey](app/models.py#L147). Incluir apenas bancos activos e permitir várias chaves por banco. Conservar as datas de chaves antigas para validar documentos emitidos antes de uma rotação ou revogação.
- [ ] Documentar como importar, rodar e revogar chaves públicas. Em homologação, importar uma única vez o banco `9999` e a chave `demo-1` do [registo de demonstração](../frontend/public/padrao/issuer.json). Repetir a importação sem criar duplicados. Excluir estes dados de produção.
- [ ] Garantir que uma nova consulta reflecte a revogação. Testar a resposta vazia, banco inactivo, rotação de chave e consulta anónima em `tests/test_issuers.py`.

**Contrato proposto para a nova rota** — responder com HTTP 200 e uma lista JSON, uma entrada por chave. Sem emissores, devolver `[]`. Confirmar o formato com o frontend antes de ligar a rota.

| Campo | Origem e formato |
| --- | --- |
| `bank_code`, `name` | Código textual de quatro dígitos e nome de `Bank`. Preservar zeros iniciais. |
| `kid`, `algorithm` | Identificador da chave e algoritmo registado, `Ed25519` ou `ES256`. |
| `public_key_pem` | Chave pública SPKI em PEM. Excluir material privado e campos internos. |
| `valid_from`, `valid_to`, `revoked_at` | Instantes ISO 8601 com fuso. Os dois últimos admitem `null`. |

### Testes de compatibilidade TCK1

Usar o [vector assinado](../frontend/public/padrao/exemplo-qr.txt), os [PDFs da web](../frontend/public/padrao/) e o [modelo do banco fictício](tests/fixtures/templates/banco_ficticio.yaml). Executar os casos no [verificador Python](tests/test_qr_signature.py) e repetir com a API e o worker em homologação.

| Caso | Resultado esperado |
| --- | --- |
| `original.pdf` com chave válida | Sinal `QR_SIGNATURE_VALID` e campos extraídos correctamente. |
| `divergente.pdf` | `QR_FIELDS_MISMATCH` no valor. |
| `assinatura-invalida.pdf` | `QR_SIGNATURE_INVALID`. |
| `chave-desconhecida.pdf` | `QR_UNKNOWN_KEY`, sem prova de emissão. |
| Revogação antes de `ts` ou exactamente em `ts` | Assinatura inválida. Revogação posterior preserva a validade histórica. |
| Banco diferente do associado à chave ou campos obrigatórios incompletos | Verificar que o sistema não atribui prova de emissão indevidamente. |

Validar os limites inclusivos de `valid_from` e `valid_to`, a tolerância de 60 segundos e as referências com zeros iniciais. Distinguir o sinal do QR do veredito global de risco. Nenhum deles confirma a entrada de dinheiro.

## 2. Corrigir antes do piloto com comerciantes

- [ ] **Reenvios.** Reproduzir em PostgreSQL a possível cópia de um resultado desactualizado no [upload](app/routers/verifications.py#L217) e no [worker](app/pipeline/runner.py#L288). Reenviar o mesmo PDF com outro `expected_amount`, depois com outro `expected_account_id`. Testar ainda um PDF diferente com a mesma referência. Preservar `duplicate_of` e avaliar as divergências do pedido actual. Cobrir os casos em [test_verifications.py](tests/test_verifications.py).
- [ ] **Dados devolvidos.** Definir os campos públicos de `VerificationOut.fields`. Excluir `source_iban_hmac` e `dest_iban_hmac` das respostas de criação e detalhe, mantendo os valores internos necessários à detecção de reutilização. Testar também os duplicados e rever os registos de erros.
- [ ] **Sessões e processamento.** Configurar a origem web de homologação em `CORS_ORIGINS` e validar login, renovação por cookie, logout e isolamento entre dois comerciantes. Testar upload multipart, resposta 202, consulta até ao estado final, histórico e eliminação. Confirmar que um duplicado já concluído pode chegar na resposta inicial.
- [ ] **Docker e OCR.** Executar `docker compose build`. Instalar Tesseract com o idioma `por` no [workflow de CI](../.github/workflows/backend.yml). Confirmar que os três testes de [extracção](tests/test_extract.py) anteriormente saltados executam e passam.

## 3. Preparar produção

- [ ] Criar `docker-compose.prod.yml` e configurar HTTPS com Caddy ou equivalente, `ENV=prod`, segredos separados, processos sem privilégios de root, PostgreSQL interno e acesso restrito à documentação da API.
- [ ] Automatizar migrações antes do arranque, publicação e reversão. Verificar que API e worker partilham armazenamento persistente. Ensaiar cópias de segurança e restauro numa instância isolada.
- [ ] Monitorizar erros, idade da fila e disponibilidade do worker. O `/health` actual verifica a base de dados. Parar e reiniciar o worker em homologação e confirmar que os pedidos pendentes terminam.
- [ ] Documentar retenção, eliminação e dados derivados que permanecem. Testar a limpeza dos ficheiros e mapas ELA após o prazo configurado.

## 4. Dependências externas para aceitar comprovativos reais

| A obter com a equipa e os emissores | Trabalho do backend |
| --- | --- |
| Pelo menos 20 amostras autorizadas por origem prevista em [ESTADO.md](ESTADO.md) — Multicaixa Express, BAI, BFA, BIC e Atlântico | Guardar em `samples/` fora do Git. Criar e testar os modelos YAML por formato. Começar por uma origem validada. |
| Códigos oficiais BNA, referências, comissões e impostos | Popular `banks` e testar as regras de cada origem. |
| Certificados de assinatura PDF e chaves públicas QR aplicáveis | Configurar `config/trust/` e `bank_keys`. Confirmar a origem do material de confiança. |
| Amostras independentes para avaliação | Medir precisão do OCR por campo, falsos positivos e falsos negativos com `scripts/eval_ocr.py` e `scripts/eval_samples.py`. Versionar a calibração de [rules.yaml](config/rules.yaml). |

## 5. Entregas posteriores

- [ ] Antes de cobrar, implementar planos, saldo por comerciante, débitos sem duplicação e confirmação de pagamento no servidor. O saldo da web é simulado.
- [ ] Avaliar fontes inconsistentes em imagens, detecção de regiões copiadas com ORB e desalinhamento da grelha 8×8 na ELA. Medir o efeito nos falsos positivos.

## Verificação de cada entrega

Executar a partir de `backend/` com o ambiente do [README](README.md) activo. Apontar `DATABASE_URL` e `TEST_DATABASE_URL` para uma base exclusiva de testes. A [rotina de testes](tests/conftest.py) limpa as tabelas.

```sh
ruff check .
ruff format --check .
alembic upgrade head
alembic check
pytest -rs
```

Na revisão, incluir o resultado dos testes, os casos saltados e as dependências externas que ainda impedem a validação. Para a primeira entrega, incluir também um exemplo da resposta de `GET /v1/issuers` em homologação e o resultado dos testes de revogação.
