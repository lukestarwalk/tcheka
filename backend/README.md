# API do Tcheka

API que recebe comprovativos de transferência bancária (PDF, PNG, JPG) e devolve um veredito sobre a autenticidade, com as razões. É usada pela web (`../frontend/`) e pela aplicação Flutter (`../mobile/`).

## Requisitos

- Python 3.12
- Docker Desktop (com WSL2 no Windows), a partir do passo do Docker Compose. Em alternativa, PostgreSQL 16 instalado localmente.

## Correr localmente

```
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
copy .env.example .env
```

No Linux/macOS: `source .venv/bin/activate` e `cp .env.example .env`.

Preencher `JWT_SECRET`, `REF_PEPPER` e `IBAN_PEPPER` no `.env`, um valor diferente para cada:

```
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Arrancar a API (precisa da base de dados, ver abaixo):

```
alembic upgrade head
uvicorn app.main:app --reload
```

A documentação OpenAPI fica em http://localhost:8000/docs.

## Base de dados

Com Postgres local (em vez do Docker), criar o utilizador e as bases uma vez:

```
psql -U postgres -c "CREATE USER tcheka PASSWORD 'tcheka';" -c "CREATE DATABASE tcheka OWNER tcheka;" -c "CREATE DATABASE tcheka_test OWNER tcheka;"
```

Migrações:

```
alembic upgrade head                      # aplicar todas
alembic downgrade -1                      # desfazer a última
alembic revision --autogenerate -m "..."  # nova migração depois de alterar app/models.py
```

## Variáveis de ambiente

| Variável | Por defeito | Descrição |
|---|---|---|
| `ENV` | `dev` | `dev` ou `prod` |
| `DATABASE_URL` | `postgresql+psycopg://tcheka:tcheka@localhost:5432/tcheka` | Ligação ao Postgres |
| `JWT_SECRET` | obrigatório | Assinatura dos access tokens (mín. 32 caracteres) |
| `REF_PEPPER` | obrigatório | Segredo do HMAC das referências (mín. 32 caracteres) |
| `IBAN_PEPPER` | obrigatório | Segredo do HMAC dos IBAN (mín. 32 caracteres) |
| `ACCESS_TOKEN_MINUTES` | `15` | Validade do access token |
| `REFRESH_TOKEN_DAYS` | `30` | Validade do refresh token |
| `STORAGE_DIR` | `storage` | Pasta dos ficheiros enviados |
| `MAX_UPLOAD_MB` | `10` | Tamanho máximo do ficheiro |
| `MAX_PDF_PAGES` | `3` | Páginas máximas de um PDF |
| `MAX_IMAGE_PIXELS` | `25000000` | Píxeis máximos de uma imagem |
| `FILE_RETENTION_DAYS` | `30` | Dias até o ficheiro ser apagado |
| `CORS_ORIGINS` | `["http://localhost:5173"]` | Origens autorizadas (lista JSON) |
| `TIMEZONE` | `Africa/Luanda` | Fuso usado na apresentação das datas |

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
| `tests/test_config.py` | Valores por defeito, leitura das variáveis de ambiente e rejeição de segredos curtos |
| `tests/test_health.py` | `GET /health` responde `200` com a BD em cima e `503` com a BD em baixo |
| `tests/test_logging.py` | IBAN, emails e telefones aparecem mascarados nos logs |
| `tests/test_migrations.py` | As migrações criam e removem todas as tabelas e batem certo com `app/models.py` |

Os testes de migrações usam `TEST_DATABASE_URL` (por defeito `postgresql+psycopg://tcheka:tcheka@localhost:5432/tcheka_test`) e são saltados se o Postgres não estiver a correr.

Testes à mão:

```
# a configuração é lida do .env (deve mostrar 10485760)
python -c "from app.config import get_settings; print(get_settings().max_upload_bytes)"

# sem segredos no .env, tem de falhar com ValidationError
python -c "from app.config import Settings; Settings(_env_file=None)"

# aplicar as migrações e ver as 15 tabelas
alembic upgrade head
psql -U tcheka -d tcheka -c "\dt"

# com a API a correr: {"status":"ok","database":"ok"}
curl http://localhost:8000/health

# com o Postgres parado: 503 e {"status":"degraded","database":"indisponível"}
curl -i http://localhost:8000/health
```

## Docker

Serviços: `db` (Postgres 16), `api` e `worker` (mesma imagem, com Tesseract `por`). Precisa do `.env` preenchido.

```
docker compose up --build
docker compose down          # parar
docker compose down -v       # parar e apagar a BD e os ficheiros
```

A `api` responde em http://localhost:8000 e tem healthcheck em `/health`. O `worker` ainda só confirma que a configuração carrega e termina; passa a processar a fila na Fase 2.

Testes à mão do Docker:

```
docker --version
docker compose version

# imagem constrói sem erros
docker compose build

# Tesseract com português instalado (a lista tem de incluir "por")
docker compose run --rm --no-deps api tesseract --list-langs

# a BD fica "healthy"
docker compose up -d db
docker compose ps

# api fica "healthy" e responde no /health; worker mostra "worker ok"
docker compose up -d
docker compose ps
curl http://localhost:8000/health
```
