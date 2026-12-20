from fastapi.testclient import TestClient

from app.main import app

ORIGIN = "http://localhost:5173"


def test_cors_preflight_allows_configured_origin():
    response = TestClient(app).options(
        "/v1/auth/login",
        headers={
            "Origin": ORIGIN,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == ORIGIN
    assert response.headers["access-control-allow-credentials"] == "true"


def test_cors_rejects_unknown_origin():
    response = TestClient(app).options(
        "/v1/auth/login",
        headers={"Origin": "https://outro.site", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in response.headers


def test_not_found_and_method_errors_are_in_portuguese():
    client = TestClient(app)
    assert client.get("/nao-existe").json() == {"detail": "Recurso não encontrado."}
    response = client.delete("/health")
    assert response.status_code == 405
    assert response.json() == {"detail": "Método não permitido neste endereço."}


def test_unexpected_error_hides_internals():
    @app.get("/teste-erro-interno", include_in_schema=False)
    def boom():
        raise RuntimeError("C:/segredo/caminho interno")

    try:
        response = TestClient(app, raise_server_exceptions=False).get("/teste-erro-interno")
    finally:
        app.router.routes.pop()
    assert response.status_code == 500
    assert response.json() == {"detail": "Ocorreu um erro interno. Tente novamente mais tarde."}
    assert "segredo" not in response.text


def test_openapi_lists_auth_and_merchant_routes():
    paths = TestClient(app).get("/openapi.json").json()["paths"]
    for path in ["/v1/auth/register", "/v1/auth/login", "/v1/me", "/v1/merchant/accounts"]:
        assert path in paths
