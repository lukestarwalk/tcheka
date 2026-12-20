from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import MerchantAccount

from conftest import login

IBAN = "AO06004400006729503010102"


def add_account(client, headers, iban=IBAN, label="Conta principal"):
    return client.post(
        "/v1/merchant/accounts", headers=headers, json={"iban": iban, "label": label}
    )


def add_operator(client, headers, email):
    return client.post(
        "/v1/merchant/operators",
        headers=headers,
        json={"email": email, "password": "password-operador"},
    )


def test_add_account_stores_only_hmac_and_masked_iban(client, database, merchant_a):
    response = add_account(client, merchant_a)
    assert response.status_code == 201
    body = response.json()
    assert body["iban_masked"] == "AO06 •••• •••• •••• •••• 0102"
    assert body["bank_code"] == "0044"
    assert body["created_at"].endswith("Z") or body["created_at"].endswith("+00:00")
    assert IBAN not in response.text

    with Session(database) as db:
        account = db.scalar(select(MerchantAccount))
    assert len(account.iban_hmac) == 64
    assert IBAN not in account.iban_hmac


def test_add_account_rejects_invalid_iban(client, merchant_a):
    response = add_account(client, merchant_a, iban="AO06004400006729503010103")
    assert response.status_code == 422
    assert response.json()["detail"] == "Os dígitos de controlo do IBAN não batem certo."


def test_add_same_account_twice_conflicts(client, merchant_a):
    assert add_account(client, merchant_a).status_code == 201
    assert (
        add_account(client, merchant_a, iban="ao06 0044 0000 6729 5030 1010 2").status_code == 409
    )


def test_operator_can_login_and_read_accounts_but_not_manage(client, merchant_a):
    add_account(client, merchant_a)
    assert add_operator(client, merchant_a, "caixa@loja-a.ao").status_code == 201
    operator = login(client, "caixa@loja-a.ao", "password-operador")

    me = client.get("/v1/me", headers=operator).json()
    assert me["role"] == "operator"
    assert len(client.get("/v1/merchant/accounts", headers=operator).json()) == 1
    assert add_account(client, operator).status_code == 403
    assert add_operator(client, operator, "outro@loja-a.ao").status_code == 403
    assert client.get("/v1/merchant/operators", headers=operator).status_code == 403


def test_deactivated_operator_cannot_login(client, merchant_a):
    operator_id = add_operator(client, merchant_a, "caixa@loja-a.ao").json()["id"]
    operator = login(client, "caixa@loja-a.ao", "password-operador")

    response = client.post(f"/v1/merchant/operators/{operator_id}/deactivate", headers=merchant_a)
    assert response.status_code == 200
    assert response.json()["active"] is False
    assert client.get("/v1/me", headers=operator).status_code == 401
    relogin = client.post(
        "/v1/auth/login", json={"email": "caixa@loja-a.ao", "password": "password-operador"}
    )
    assert relogin.status_code == 403


def test_merchant_a_cannot_see_merchant_b_data(client, merchant_a, merchant_b):
    add_account(client, merchant_b)
    add_operator(client, merchant_b, "caixa@loja-b.ao")

    assert client.get("/v1/merchant/accounts", headers=merchant_a).json() == []
    assert client.get("/v1/merchant/operators", headers=merchant_a).json() == []
    assert client.get("/v1/me", headers=merchant_a).json()["merchant"]["nif"] == "5000000001"


def test_merchant_a_cannot_modify_merchant_b_operator(client, merchant_a, merchant_b):
    operator_id = add_operator(client, merchant_b, "caixa@loja-b.ao").json()["id"]

    response = client.post(f"/v1/merchant/operators/{operator_id}/deactivate", headers=merchant_a)
    assert response.status_code == 404
    assert response.json()["detail"] == "Operador não encontrado."
    login(client, "caixa@loja-b.ao", "password-operador")


def test_merchant_a_cannot_delete_merchant_b_account(client, database, merchant_a, merchant_b):
    account_id = add_account(client, merchant_b).json()["id"]

    response = client.delete(f"/v1/merchant/accounts/{account_id}", headers=merchant_a)
    assert response.status_code == 404
    with Session(database) as db:
        assert db.scalar(select(func.count()).select_from(MerchantAccount)) == 1


def test_same_iban_can_belong_to_two_merchants(client, merchant_a, merchant_b):
    assert add_account(client, merchant_a).status_code == 201
    assert add_account(client, merchant_b).status_code == 201


def test_owner_deletes_own_account(client, merchant_a):
    account_id = add_account(client, merchant_a).json()["id"]
    assert (
        client.delete(f"/v1/merchant/accounts/{account_id}", headers=merchant_a).status_code == 204
    )
    assert client.get("/v1/merchant/accounts", headers=merchant_a).json() == []


def test_merchant_routes_require_authentication(client):
    for method, path in [
        ("get", "/v1/merchant/accounts"),
        ("post", "/v1/merchant/accounts"),
        ("get", "/v1/merchant/operators"),
        ("post", "/v1/merchant/operators"),
        ("delete", "/v1/merchant/accounts/00000000-0000-0000-0000-000000000000"),
    ]:
        assert getattr(client, method)(path).status_code == 401, path
