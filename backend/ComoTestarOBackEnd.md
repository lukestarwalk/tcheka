# Como testar o backend

Passos para pôr o backend a correr numa máquina Windows sem Docker e confirmar que funciona. Todos os comandos são para PowerShell e correm dentro da pasta `backend/`, salvo indicação em contrário.

## 1. Requisitos

- Python 3.12 (`python --version`)
- PostgreSQL 16 ou mais recente, instalado a partir de https://www.postgresql.org/download/windows/. Guardar a password do utilizador `postgres` escolhida na instalação.
- Opcional: Tesseract 5 com o idioma `por`. Sem ele, os testes de OCR são saltados e as imagens enviadas ficam `unreadable`. Os PDF funcionam na mesma.

Confirmar que o Postgres está a correr:

```powershell
Get-Service postgresql*
```

O estado tem de ser `Running`. Se estiver `Stopped`: `Start-Service postgresql-x64-<versão>` num PowerShell como Administrador.

## 2. Base de dados (uma vez)

```powershell
psql -U postgres -c "CREATE USER tcheka PASSWORD 'tcheka';" -c "CREATE DATABASE tcheka OWNER tcheka;" -c "CREATE DATABASE tcheka_test OWNER tcheka;"
```

Pede a password do `postgres`. Se o `psql` não for reconhecido, usar o caminho completo: `& "C:\Program Files\PostgreSQL\<versão>\bin\psql.exe" ...`.

A `tcheka` é para correr a API; a `tcheka_test` é usada pelos testes, que esperam o utilizador `tcheka` com a password `tcheka`.

## 3. Ambiente Python (uma vez)

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
copy .env.example .env
```

Se o PowerShell recusar o `activate` por causa da política de execução:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

Depois de activar, o prompt começa por `(.venv)`. Cada terminal novo precisa de `.venv\Scripts\activate` outra vez.

## 4. Preencher o `.env`

No `.env`:

```
POSTGRES_PASSWORD=tcheka
DATABASE_URL=postgresql+psycopg://tcheka:tcheka@localhost:5432/tcheka
```

`JWT_SECRET`, `REF_PEPPER` e `IBAN_PEPPER` precisam de pelo menos 32 caracteres, um valor diferente para cada. Gerar com (correr três vezes):

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

O `.env` não vai para o repositório; cada um tem o seu.

## 5. Testes automáticos

Com o venv activo:

```powershell
ruff check .
ruff format --check .
pytest
```

Resultado esperado: cerca de 219 testes passam e 3 são saltados (OCR, quando o Tesseract não está instalado). Os avisos de `httpx` e `pyhanko` no fim vêm das bibliotecas e podem ser ignorados.

Se aparecerem muitos `skipped`, o Postgres não está acessível: os testes que precisam da BD são saltados em vez de falhar. Para usar outra ligação nos testes:

```powershell
$env:TEST_DATABASE_URL = "postgresql+psycopg://utilizador:password@localhost:5432/tcheka_test"
```

Só um ficheiro: `pytest tests/test_auth.py -v`.

## 6. Correr a API e o worker

Criar as tabelas na base `tcheka` (uma vez, e de novo sempre que houver migrações novas):

```powershell
alembic upgrade head
```

As linhas `INFO` a vermelho são normais.

Depois, em dois terminais, ambos com o venv activo:

```powershell
# terminal 1
uvicorn app.main:app --reload

# terminal 2
python -m app.worker
```

Sem o worker, os uploads ficam sempre em `pending`.

Confirmar: http://localhost:8000/health deve responder `{"status":"ok", ...}`.

## 7. Testar à mão

### Pelo browser (mais fácil)

1. Abrir http://localhost:8000/docs.
2. `POST /v1/auth/register` com, por exemplo:
   ```json
   {"name": "Loja", "nif": "5417000000", "email": "dono@loja.ao", "phone": "923000000", "password": "password-segura"}
   ```
3. `POST /v1/auth/login` com o email e a password. Copiar o `access_token` da resposta.
4. Carregar em **Authorize** (canto superior direito), colar o token e confirmar.
5. `POST /v1/verifications`: escolher um ficheiro PDF, PNG ou JPG. A resposta é `202` com um `id`.
6. `GET /v1/verifications/{id}` com esse `id`: ao fim de uns segundos o estado passa a `done` (ou `unreadable`) com o veredito e as razões.

O token dura 15 minutos; depois é preciso fazer login outra vez.

### Pela linha de comandos

No PowerShell, `curl` é um atalho para outro comando: usar sempre `curl.exe`.

```powershell
curl.exe -X POST http://localhost:8000/v1/auth/login -H "Content-Type: application/json" -d '{\"email\":\"dono@loja.ao\",\"password\":\"password-segura\"}'

$T = "<access_token>"
curl.exe http://localhost:8000/v1/me -H "Authorization: Bearer $T"
curl.exe -X POST http://localhost:8000/v1/verifications -H "Authorization: Bearer $T" -F "file=@C:\caminho\comprovativo.pdf"
curl.exe http://localhost:8000/v1/verifications/<id> -H "Authorization: Bearer $T"
```

### Comprovativos de teste

Ainda não há templates de bancos reais, por isso um comprovativo verdadeiro enviado à API fica `unreadable`. Para ver o motor de risco a funcionar há comprovativos sintéticos de um banco fictício (código `9999`), genuínos e adulterados:

```powershell
python -m scripts.make_samples samples\sinteticos
python -m scripts.eval_samples samples\sinteticos tests\fixtures\templates
```

O segundo comando mostra quantos adulterados foram apanhados e quantos genuínos foram marcados por engano. A pasta `samples/` não vai para o repositório.

### Administrador

```powershell
python -m app.cli create-admin --email admin@exemplo.ao
```

Pede a password no terminal. O admin entra pelo mesmo `POST /v1/auth/login` e acede às rotas `/v1/admin/...`.

## Problemas comuns

| Erro | Causa e solução |
|---|---|
| `ModuleNotFoundError: No module named 'sqlalchemy'` (ou outro módulo) | O venv não está activo nesse terminal. Correr `.venv\Scripts\activate`. |
| `jwt_secret ... String should have at least 32 characters` | Segredos vazios ou curtos no `.env`. Ver o passo 4. |
| `connection to server at "localhost" ... Connection refused` | O Postgres não está a correr. Ver o passo 1. Se o serviço não aparecer em `Get-Service postgresql*`, reinstalar o Postgres ou registar o serviço com `pg_ctl register` como Administrador. |
| `password authentication failed for user "tcheka"` | A password no `.env` não bate com a do utilizador criado no passo 2. |
| `relation "..." does not exist` | Faltou `alembic upgrade head`. |
| Upload fica sempre `pending` | O worker não está a correr (terminal 2). |
| `429 Too Many Requests` no login ou registo | Rate limit: 5 logins e 3 registos por minuto por IP. Esperar um minuto. |
| Password do `postgres` esquecida | Num PowerShell como Administrador, copiar `pg_hba.conf` (na pasta `data` do Postgres) para `pg_hba.conf.bak`, trocar `scram-sha-256` por `trust`, reiniciar o serviço, correr `psql -U postgres -c "ALTER USER postgres PASSWORD 'nova';"`, repor o `.bak` e reiniciar outra vez. Não deixar o `trust` ficar. |
