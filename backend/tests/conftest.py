import os
import shutil
import tempfile
from pathlib import Path

import pytest

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://tcheka:tcheka@localhost:5432/tcheka_test"
)
FIXTURES = Path(__file__).resolve().parent / "fixtures"
STORAGE = Path(tempfile.mkdtemp(prefix="tcheka-storage-"))
# Valores só para testes; definidos antes de a app ler a configuração.
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ.setdefault("JWT_SECRET", "test-only-jwt-secret-0123456789abcdef")
os.environ.setdefault("REF_PEPPER", "test-only-ref-pepper-0123456789abcdef")
os.environ.setdefault("IBAN_PEPPER", "test-only-iban-pepper-0123456789abcdef")
os.environ["TEMPLATES_DIR"] = str(FIXTURES / "templates")
os.environ["STORAGE_DIR"] = str(STORAGE)

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.exc import OperationalError  # noqa: E402

from app.db import Base, get_engine  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(STORAGE, ignore_errors=True)


def tesseract_ready() -> bool:
    from app.pipeline.extract.ocr import OCR_LANGUAGE, tesseract_languages

    return OCR_LANGUAGE in tesseract_languages()


needs_tesseract = pytest.mark.skipif(
    not tesseract_ready(), reason="Tesseract com 'por' não está instalado"
)


@pytest.fixture
def rules():
    from app.pipeline.scoring import load_rules

    return load_rules()


def alembic_config() -> Config:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", TEST_DATABASE_URL)
    return config


@pytest.fixture
def database():
    engine = get_engine()
    try:
        engine.connect().close()
    except OperationalError:
        pytest.skip("Postgres de teste indisponível (TEST_DATABASE_URL)")
    command.upgrade(alembic_config(), "head")
    yield engine
    tables = ", ".join(table.name for table in Base.metadata.sorted_tables)
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest.fixture
def client(database):
    from app.deps import limiter
    from app.main import app

    limiter.reset()
    with TestClient(app) as test_client:
        yield test_client


def register(client: TestClient, nif: str, email: str, password: str = "password-segura"):
    response = client.post(
        "/v1/auth/register",
        json={
            "name": f"Loja {nif}",
            "nif": nif,
            "email": email,
            "phone": "+244 923 000 000",
            "password": password,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def login(client: TestClient, email: str, password: str = "password-segura") -> dict:
    response = client.post("/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
def merchant_a(client):
    register(client, "5000000001", "a@loja-a.ao")
    return login(client, "a@loja-a.ao")


@pytest.fixture
def merchant_b(client):
    register(client, "5000000002", "b@loja-b.ao")
    return login(client, "b@loja-b.ao")


@pytest.fixture
def db(database):
    from sqlalchemy.orm import Session

    with Session(database) as session:
        yield session


def upload(client: TestClient, headers: dict, content: bytes, name: str = "c.pdf", **form):
    return client.post(
        "/v1/verifications",
        headers=headers,
        files={"file": (name, content, "application/octet-stream")},
        data={key: str(value) for key, value in form.items()},
    )


def process_all() -> int:
    from app.worker import process_one

    count = 0
    while process_one():
        count += 1
    return count


def upload_and_process(client: TestClient, headers: dict, content: bytes, **form) -> dict:
    response = upload(client, headers, content, **form)
    assert response.status_code == 202, response.text
    process_all()
    result = client.get(f"/v1/verifications/{response.json()['id']}", headers=headers)
    assert result.status_code == 200
    return result.json()
