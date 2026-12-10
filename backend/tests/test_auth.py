from datetime import UTC, datetime, timedelta

import jwt
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import AuditLog, RefreshToken, User

from conftest import login, register

PASSWORD = "password-segura"


def test_register_creates_merchant_and_owner(client):
    body = register(client, "5000000001", "Dono@Loja.ao")
    assert body["email"] == "dono@loja.ao"
    assert body["role"] == "owner"
    assert body["merchant"]["nif"] == "5000000001"
    assert "password" not in str(body)


def test_password_is_stored_with_argon2(client, database):
    register(client, "5000000001", "dono@loja.ao")
    with Session(database) as db:
        user = db.scalar(select(User))
    assert user.password_hash.startswith("$argon2id$")
    assert PASSWORD not in user.password_hash


def test_register_rejects_duplicates(client):
    register(client, "5000000001", "dono@loja.ao")
    same_nif = client.post(
        "/v1/auth/register",
        json={
            "name": "Outra",
            "nif": "5000000001",
            "email": "outro@loja.ao",
            "phone": "923000000",
            "password": PASSWORD,
        },
    )
    assert same_nif.status_code == 409
    assert same_nif.json()["detail"] == "Já existe uma conta com este NIF ou este email."


def test_register_validation_errors_are_in_portuguese_and_hide_values(client):
    response = client.post(
        "/v1/auth/register",
        json={"name": "L", "nif": "50-00", "email": "não-é-email", "password": "curta"},
    )
    assert response.status_code == 422
    body = response.json()
    assert body["detail"] == "Dados inválidos."
    messages = {error["field"]: error["message"] for error in body["errors"]}
    assert messages["body.name"] == "Tem de ter pelo menos 2 caracteres."
    assert messages["body.nif"] == "Formato inválido."
    assert messages["body.email"] == "Formato inválido."
    assert messages["body.phone"] == "Campo obrigatório."
    assert messages["body.password"] == "Tem de ter pelo menos 8 caracteres."
    assert "curta" not in response.text


def test_login_returns_access_token_and_refresh_cookie(client):
    register(client, "5000000001", "dono@loja.ao")
    response = client.post("/v1/auth/login", json={"email": "DONO@loja.ao", "password": PASSWORD})
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 15 * 60
    cookie = response.headers["set-cookie"]
    assert "refresh_token=" in cookie
    assert "HttpOnly" in cookie
    assert "Path=/v1/auth" in cookie


def test_login_wrong_password_and_unknown_email_give_same_error(client):
    register(client, "5000000001", "dono@loja.ao")
    wrong = client.post("/v1/auth/login", json={"email": "dono@loja.ao", "password": "errada!!"})
    unknown = client.post("/v1/auth/login", json={"email": "x@loja.ao", "password": PASSWORD})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() == {"detail": "Email ou password incorrectos."}


def test_me_returns_authenticated_user(client):
    register(client, "5000000001", "dono@loja.ao")
    headers = login(client, "dono@loja.ao")
    response = client.get("/v1/me", headers=headers)
    assert response.status_code == 200
    assert response.json()["email"] == "dono@loja.ao"
    assert response.json()["merchant"]["name"] == "Loja 5000000001"


def test_protected_route_requires_token(client):
    assert client.get("/v1/me").status_code == 401
    bad = client.get("/v1/me", headers={"Authorization": "Bearer nao-e-um-jwt"})
    assert bad.status_code == 401
    assert bad.json()["detail"] == "Sessão inválida ou expirada. Inicie sessão novamente."


def test_expired_and_forged_tokens_are_rejected(client):
    body = register(client, "5000000001", "dono@loja.ao")
    expired = jwt.encode(
        {"sub": body["id"], "exp": datetime.now(UTC) - timedelta(minutes=1)},
        "test-only-jwt-secret-0123456789abcdef",
        algorithm="HS256",
    )
    forged = jwt.encode(
        {"sub": body["id"], "exp": datetime.now(UTC) + timedelta(minutes=5)},
        "outro-segredo-qualquer-com-32-caracteres!",
        algorithm="HS256",
    )
    for token in (expired, forged):
        response = client.get("/v1/me", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401


def test_deactivated_user_loses_access_immediately(client, database):
    register(client, "5000000001", "dono@loja.ao")
    headers = login(client, "dono@loja.ao")
    with Session(database) as db:
        db.execute(update(User).values(active=False))
        db.commit()
    assert client.get("/v1/me", headers=headers).status_code == 401
    response = client.post("/v1/auth/login", json={"email": "dono@loja.ao", "password": PASSWORD})
    assert response.status_code == 403


def test_refresh_rotates_token(client):
    register(client, "5000000001", "dono@loja.ao")
    login(client, "dono@loja.ao")
    first = client.cookies.get("refresh_token")

    response = client.post("/v1/auth/refresh")
    assert response.status_code == 200
    assert response.json()["access_token"]
    second = client.cookies.get("refresh_token")
    assert second and second != first


def test_reused_refresh_token_revokes_all_sessions(client, database):
    register(client, "5000000001", "dono@loja.ao")
    login(client, "dono@loja.ao")
    stolen = client.cookies.get("refresh_token")
    assert client.post("/v1/auth/refresh").status_code == 200

    client.cookies.set("refresh_token", stolen, path="/v1/auth")
    assert client.post("/v1/auth/refresh").status_code == 401
    with Session(database) as db:
        active = db.scalars(select(RefreshToken).where(RefreshToken.revoked_at.is_(None))).all()
    assert active == []


def test_logout_revokes_refresh_token(client):
    register(client, "5000000001", "dono@loja.ao")
    login(client, "dono@loja.ao")
    token = client.cookies.get("refresh_token")
    assert client.post("/v1/auth/logout").status_code == 204

    client.cookies.set("refresh_token", token, path="/v1/auth")
    assert client.post("/v1/auth/refresh").status_code == 401


def test_refresh_without_cookie_is_rejected(client):
    assert client.post("/v1/auth/refresh").status_code == 401


def test_login_is_rate_limited(client):
    register(client, "5000000001", "dono@loja.ao")
    statuses = [
        client.post(
            "/v1/auth/login", json={"email": "dono@loja.ao", "password": "errada!!"}
        ).status_code
        for _ in range(6)
    ]
    assert statuses[:5] == [401] * 5
    assert statuses[5] == 429


def test_auth_events_go_to_audit_log_without_personal_data(client, database):
    register(client, "5000000001", "dono@loja.ao")
    login(client, "dono@loja.ao")
    client.post("/v1/auth/login", json={"email": "dono@loja.ao", "password": "errada!!"})
    with Session(database) as db:
        rows = db.scalars(select(AuditLog).order_by(AuditLog.id)).all()
    assert [row.action for row in rows] == ["register", "login", "login_failed"]
    assert all("dono@loja.ao" not in str(row.data) for row in rows)
