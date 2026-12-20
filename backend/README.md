# API do Tcheka

API que recebe comprovativos de transferência bancária (PDF, PNG, JPG) e devolve um veredito sobre a autenticidade, com as razões. É usada pela web (`../frontend/`) e pela aplicação Flutter (`../mobile/`).

## Stack

- Python 3.12, FastAPI e Uvicorn
- Pydantic v2 e pydantic-settings
- PostgreSQL 16, SQLAlchemy 2 (síncrono, psycopg 3) e Alembic
- argon2-cffi (passwords), PyJWT (access token) e refresh token opaco guardado em hash
- slowapi (rate limit no login, no registo e nas contestações públicas)
- pdfplumber, pypdf, pypdfium2 e pyHanko (texto, estrutura, renderização e assinatura de PDF)
- Pillow, numpy, OpenCV e imagehash (ELA, QR e hash perceptual)
- Tesseract 5 com português (pytesseract), instalado na imagem Docker
- cryptography (QR TCK1 assinado) e PyYAML (regras e templates de banco)
- pytest, httpx e ruff

Alojamento previsto: uma VPS Linux (ou VM no Azure) com Docker Compose (serviços `api`, `worker`, `db` e `caddy`, com HTTPS automático pelo Caddy). A configuração de produção ainda não existe no repositório.

## Requisitos

- Python 3.12
- Docker Desktop (com WSL2 no Windows), ou PostgreSQL 16 instalado localmente.

## Correr localmente

```
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
copy .env.example .env
```

No Linux/macOS: `source .venv/bin/activate` e `cp .env.example .env`.

Preencher no `.env` a `POSTGRES_PASSWORD`, o `DATABASE_URL` (com a mesma password) e o `JWT_SECRET`, `REF_PEPPER` e `IBAN_PEPPER`, um valor diferente para cada:

```
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Arrancar a API e o worker (precisam da base de dados, ver abaixo), cada um no seu terminal:

```
alembic upgrade head
uvicorn app.main:app --reload
python -m app.worker
```

Sem o worker os uploads ficam em `pending`. Para a OCR de imagens fora do Docker é preciso o Tesseract 5 com o idioma `por` no `PATH`; sem ele, as imagens ficam `unreadable`.

A documentação OpenAPI fica em http://localhost:8000/docs.

Criar um administrador (pede a password no terminal):

```
python -m app.cli create-admin --email admin@exemplo.ao
```

## Base de dados

Com Postgres local (em vez do Docker), criar o utilizador e as bases uma vez, com a password escolhida para o `.env`:

```
psql -U postgres -c "CREATE USER tcheka PASSWORD '<password>';" -c "CREATE DATABASE tcheka OWNER tcheka;" -c "CREATE DATABASE tcheka_test OWNER tcheka;"
```

Migrações:

```
alembic upgrade head                      # aplicar todas
alembic downgrade -1                      # desfazer a última
alembic revision --autogenerate -m "..."  # nova migração depois de alterar app/models.py
alembic check                             # confirma que os modelos e as migrações batem certo
```

Não se alteram migrações já aplicadas; cria-se sempre uma nova.

## Variáveis de ambiente

| Variável | Por defeito | Descrição |
|---|---|---|
| `ENV` | `dev` | `dev` ou `prod` (em `prod` o cookie do refresh token só vai por HTTPS) |
| `POSTGRES_PASSWORD` | obrigatório no Docker | Password do Postgres do `docker-compose.yml` |
| `DATABASE_URL` | obrigatório | Ligação ao Postgres |
| `JWT_SECRET` | obrigatório | Assinatura dos access tokens (mín. 32 caracteres) |
| `REF_PEPPER` | obrigatório | Segredo do HMAC das referências (mín. 32 caracteres) |
| `IBAN_PEPPER` | obrigatório | Segredo do HMAC dos IBAN (mín. 32 caracteres) |
| `ACCESS_TOKEN_MINUTES` | `15` | Validade do access token |
| `REFRESH_TOKEN_DAYS` | `30` | Validade do refresh token |
| `LOGIN_RATE_LIMIT` | `5/minute` | Tentativas de login por IP |
| `REGISTER_RATE_LIMIT` | `3/minute` | Registos por IP |
| `PUBLIC_DISPUTE_RATE_LIMIT` | `3/hour` | Contestações públicas por IP |
| `WORKER_POLL_SECONDS` | `2` | Espera do worker quando a fila está vazia |
| `JOB_MAX_ATTEMPTS` | `3` | Tentativas por job antes de a verificação ficar `failed` |
| `JOB_LOCK_MINUTES` | `10` | Tempo após o qual um job `running` volta à fila (worker morto) |
| `RETENTION_INTERVAL_MINUTES` | `60` | Intervalo da limpeza de ficheiros expirados |
| `RULES_PATH` | `config/rules.yaml` | Pesos e limiares do motor de risco |
| `TEMPLATES_DIR` | `app/pipeline/banks/templates` | Templates YAML dos bancos |
| `TRUST_DIR` | `config/trust` | Certificados de confiança por banco (`<código>.pem`) |
| `STORAGE_DIR` | `storage` | Pasta dos ficheiros enviados |
| `MAX_UPLOAD_MB` | `10` | Tamanho máximo do ficheiro |
| `MAX_PDF_PAGES` | `3` | Páginas máximas de um PDF |
| `MAX_IMAGE_PIXELS` | `25000000` | Píxeis máximos de uma imagem |
| `FILE_RETENTION_DAYS` | `30` | Dias até o ficheiro ser apagado |
| `CORS_ORIGINS` | `["http://localhost:5173"]` | Origens autorizadas (lista JSON) |
| `TIMEZONE` | `Africa/Luanda` | Fuso usado na apresentação das datas |

## Autenticação

- `POST /v1/auth/register`: cria o comerciante (nome, NIF, email, telefone) e o utilizador dono (`owner`), que entra com o email do comerciante.
- `POST /v1/auth/login`: devolve o access token (JWT, 15 min) no corpo e o refresh token num cookie `httpOnly` com path `/v1/auth`.
- `POST /v1/auth/refresh`: troca o refresh token por um novo. Um refresh token já usado que volte a aparecer fecha todas as sessões do utilizador.
- `POST /v1/auth/logout`: revoga o refresh token e apaga o cookie.
- `GET /v1/me`: utilizador autenticado e o seu comerciante.

As rotas protegidas usam `Authorization: Bearer <access_token>`. Perfis: `owner` (gere operadores e contas de recebimento), `operator` (só consulta) e `admin` (sem comerciante). Cada comerciante só vê e altera os seus próprios dados; um pedido a um recurso de outro comerciante responde `404`.

Os erros vêm em português no formato `{"detail": "..."}`. Os erros de validação (`422`) trazem também `errors` com o campo e a mensagem, sem repetir o valor enviado.

## Verificações

- `POST /v1/verifications` (multipart: `file`, opcionais `expected_amount` em cêntimos e `expected_account_id`): valida o ficheiro pelos magic bytes, tamanho, páginas e píxeis; PDF cifrado ou com JavaScript, acções ou ficheiros embutidos é rejeitado com `422`. Responde `202` com o `id` e o estado `pending`. O mesmo ficheiro reenviado pelo mesmo comerciante devolve logo o resultado anterior (`duplicate_of`).
- `GET /v1/verifications/{id}`: estado, veredito, pontuação, razões principais, todos os sinais e os campos extraídos (IBAN mascarado, referência só com os últimos 4 caracteres, nomes só com iniciais).
- `GET /v1/verifications?page=&page_size=&verdict=&date_from=&date_to=`: histórico paginado.
- `DELETE /v1/verifications/{id}`: apaga o ficheiro e os campos; as impressões HMAC ficam para a anti-reutilização.
- `GET /v1/verifications/{id}/record`: registo da verificação em PDF.
- `GET /v1/verifications/{id}/ela-map`: mapa de calor da ELA (só para imagens, enquanto o ficheiro não expirar).
- `GET /v1/alerts` e `POST /v1/alerts/{id}/read`: avisos de que um comprovativo deste comerciante apareceu noutro estabelecimento.

Vereditos devolvidos e equivalência no front-end: `issued_by_bank` e `consistent` → `clear`; `suspicious` e `reused` → `irregular`; estado `unreadable` → `inconclusive`. `confirmed` existe no enum mas nenhum caminho o produz.

O worker (`python -m app.worker`) apanha os jobs com `SELECT ... FOR UPDATE SKIP LOCKED`, tenta até `JOB_MAX_ATTEMPTS` vezes com backoff de 30 s, 60 s, 120 s… e à última falha marca a verificação como `failed`. De hora a hora apaga os ficheiros com mais de `FILE_RETENTION_DAYS` dias.

Pesos, limiares, regras duras e listas de editores estão em `config/rules.yaml` (versão gravada em cada verificação). Os valores actuais são iniciais e estão marcados como por calibrar (`calibrated: false`); só se acertam com comprovativos reais.

Templates de banco: um YAML por banco em `app/pipeline/banks/templates/`, com âncoras, regex por campo, campos obrigatórios, formato da referência (`reference_format.confirmed`; sem confirmação o check não gera sinal), producer esperado e `confirmed` para o template todo. A pasta ainda está vazia: os templates dos bancos reais só se escrevem com amostras reais. O template de exemplo usado nos testes é `tests/fixtures/templates/banco_ficticio.yaml`.

## Denúncias e contestações

- `POST /v1/reports` e `GET /v1/reports`: denúncia de uma verificação e/ou de um IBAN (`fake_receipt`, `reused_receipt`, `payment_not_received`, `other`). O IBAN fica só em HMAC e mascarado.
- `POST /v1/disputes`, `GET /v1/disputes`, `GET /v1/disputes/{id}`: o comerciante contesta um resultado `suspicious` ou `reused`.
- `POST /v1/public/disputes`: o titular de um IBAN pede revisão, sem conta e com rate limit.
- `GET /v1/admin/disputes?status=`, `POST /v1/admin/disputes/{id}/review`, `POST /v1/admin/disputes/{id}/decide`: só `admin`. Aceitar anula as denúncias associadas e recalcula a reputação do IBAN. Todas as decisões ficam no `audit_log`.

A reputação de um IBAN conta denúncias válidas de comerciantes distintos, com meia-vida de 90 dias e menos peso para quem já teve denúncias anuladas; com um só comerciante fica sempre limitada. Entra no motor de risco só como sinal (`IBAN_REPUTATION`).

## Scripts

```
python -m scripts.make_samples <pasta>             # comprovativos sintéticos e adulterados + labels.json
python -m scripts.eval_samples <pasta> [templates]  # matriz de confusão do motor de risco (precisa da BD)
python -m scripts.eval_ocr <pasta> [templates]      # precisão por campo e banco, com <nome>.json ao lado
python -m scripts.make_qr_keys <pasta>             # par de chaves de teste e um QR TCK1 assinado
```

Os dados sintéticos usam o banco fictício `9999`. Os comprovativos reais ficam em `samples/`, que está no `.gitignore`.

## Testes

Todos os comandos dentro de `backend/`, com o venv activo:

```
ruff check .
ruff format --check .
pytest
```

| Ficheiro | O que testa |
|---|---|
| `tests/test_smoke.py` | O pacote `app` importa sem erros |
| `tests/test_config.py` | Valores por defeito, leitura das variáveis de ambiente e rejeição de segredos curtos ou em falta |
| `tests/test_health.py` | `GET /health` responde `200` com a BD em cima e `503` com a BD em baixo |
| `tests/test_logging.py` | IBAN, emails e telefones aparecem mascarados nos logs |
| `tests/test_migrations.py` | As migrações criam e removem todas as tabelas e batem certo com `app/models.py` |
| `tests/test_iban.py` | Validação do IBAN angolano: normalização, estrutura e mod-97 |
| `tests/test_auth.py` | Registo, login, tokens expirados ou forjados, refresh rotativo, logout, rate limit e `audit_log` |
| `tests/test_merchant.py` | Operadores, contas de recebimento e isolamento entre comerciantes |
| `tests/test_http.py` | CORS, erros em português e OpenAPI |
| `tests/test_intake.py` | Magic bytes, limites, PDF cifrado ou com conteúdo activo |
| `tests/test_extract.py` | Texto do PDF com posições, texto escondido, renderização, OCR e QR |
| `tests/test_templates.py` | Formato dos templates, detecção do banco e parsing dos campos |
| `tests/test_checks.py` | Valores, datas, referência, beneficiário, metadados, estrutura e fontes do PDF |
| `tests/test_ela.py` | Histórico de compressão, ELA por campo, regiões rectangulares, WhatsApp e mapa de calor |
| `tests/test_pdf_signature.py` | Assinatura digital do PDF (válida, alterada depois, raiz desconhecida) |
| `tests/test_qr_signature.py` | QR TCK1: formato, chaves, assinatura e comparação com os campos visíveis |
| `tests/test_scoring.py` | Noisy-OR, regras duras e ordem de decisão |
| `tests/test_reuse.py` | Normalização e HMAC das impressões |
| `tests/test_verifications.py` | Upload, pipeline de ponta a ponta, reutilização, histórico, apagar, registo e alertas |
| `tests/test_worker.py` | `SKIP LOCKED`, backoff, falha final, jobs presos e retenção |
| `tests/test_reports.py` | Denúncias, reputação, contestações, decisões do admin e `app.cli` |

Os testes de OCR são saltados se o Tesseract com `por` não estiver instalado.

Os testes que precisam de BD usam `TEST_DATABASE_URL` (por defeito `postgresql+psycopg://tcheka:tcheka@localhost:5432/tcheka_test`) e são saltados se o Postgres não estiver a correr. Os segredos usados nos testes estão em `tests/conftest.py` e só servem para isso.

A CI (`.github/workflows/backend.yml`) corre o ruff, as migrações com `alembic check` e o pytest com um Postgres 16 em cada push para `main` e em cada pull request que mexa em `backend/`.

Testes à mão (com a API a correr):

```
curl -X POST http://localhost:8000/v1/auth/register -H "Content-Type: application/json" -d "{\"name\":\"Loja\",\"nif\":\"5417000000\",\"email\":\"dono@loja.ao\",\"phone\":\"923000000\",\"password\":\"password-segura\"}"
curl -c cookies.txt -X POST http://localhost:8000/v1/auth/login -H "Content-Type: application/json" -d "{\"email\":\"dono@loja.ao\",\"password\":\"password-segura\"}"
curl http://localhost:8000/v1/me -H "Authorization: Bearer <access_token>"
curl -b cookies.txt -c cookies.txt -X POST http://localhost:8000/v1/auth/refresh

# com o Postgres parado: 503 e {"status":"degraded","database":"indisponível"}
curl -i http://localhost:8000/health
```

## Docker

Serviços: `db` (Postgres 16), `api` e `worker` (mesma imagem, com Tesseract `por`). Precisa do `.env` preenchido, incluindo a `POSTGRES_PASSWORD`.

```
docker compose up --build
docker compose down          # parar
docker compose down -v       # parar e apagar a BD e os ficheiros
```

A `api` responde em http://localhost:8000 e tem healthcheck em `/health`. O `worker` processa a fila e faz a limpeza dos ficheiros expirados. As migrações correm-se à mão: `docker compose run --rm api alembic upgrade head`.

Testes à mão do Docker:

```
docker compose build
docker compose run --rm --no-deps api tesseract --list-langs   # a lista tem de incluir "por"
docker compose up -d
docker compose ps
curl http://localhost:8000/health
```

## Commits e branches

Mensagens curtas, em português, em minúsculas e no presente, sem prefixos (`feat:`, `fix:`) nem emojis: `adiciona validação de IBAN`, `corrige limite de upload`. Um commit por passo.
