import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.db import get_db
from app.main import app


class FakeSession:
    def __init__(self, fail: bool):
        self.fail = fail

    def execute(self, statement):
        if self.fail:
            raise OperationalError("SELECT 1", {}, Exception("ligação recusada"))


@pytest.fixture
def client_with_db():
    def make(fail: bool) -> TestClient:
        app.dependency_overrides[get_db] = lambda: FakeSession(fail)
        return TestClient(app)

    yield make
    app.dependency_overrides.clear()


def test_health_ok(client_with_db):
    response = client_with_db(fail=False).get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_health_database_down(client_with_db):
    response = client_with_db(fail=True).get("/health")
    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "database": "indisponível"}
