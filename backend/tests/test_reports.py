from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.cli import create_admin
from app.cli import main as cli_main
from app.models import AuditLog, IbanReputation, Merchant, Report
from app.reputation import compute_reputation, reputation_signals
from app.security import iban_hmac
from scripts.make_samples import BANK_CODE, ReceiptData, make_iban, make_pdf

from conftest import login, register, upload_and_process

DATA = ReceiptData(reference="TST0000012345")
IBAN = make_iban(BANK_CODE, "0003", "00000055555")


@pytest.fixture
def admin(client):
    create_admin("Admin@Tcheka.ao", "password-admin")
    return login(client, "admin@tcheka.ao", "password-admin")


def report_iban(client, headers, iban=IBAN, reason="fake_receipt"):
    return client.post("/v1/reports", headers=headers, json={"iban": iban, "reason": reason})


def suspicious_verification(client, headers) -> dict:
    result = upload_and_process(client, headers, make_pdf(DATA, tamper="font"))
    assert result["verdict"] == "suspicious"
    return result


def test_report_stores_only_hmac_and_masked_iban(client, merchant_a, db):
    response = report_iban(client, merchant_a, " ".join(IBAN[i : i + 4] for i in range(0, 25, 4)))
    assert response.status_code == 201
    assert response.json()["iban_masked"].endswith(IBAN[-4:])
    report = db.scalars(select(Report)).one()
    assert report.iban_hmac == iban_hmac(IBAN)
    assert IBAN not in (report.iban_masked or "")
    assert "report_created" in db.scalars(select(AuditLog.action)).all()


def test_report_validation(client, merchant_a, merchant_b):
    assert (
        client.post("/v1/reports", headers=merchant_a, json={"reason": "other"}).status_code == 422
    )
    assert report_iban(client, merchant_a, "AO06000000000000000000000").status_code == 422
    assert report_iban(client, merchant_a, reason="inventado").status_code == 422
    other = upload_and_process(client, merchant_b, make_pdf(DATA))
    response = client.post(
        "/v1/reports",
        headers=merchant_a,
        json={"verification_id": other["id"], "reason": "fake_receipt"},
    )
    assert response.status_code == 404


def test_report_by_verification_uses_source_iban(client, merchant_a, db):
    verification = upload_and_process(client, merchant_a, make_pdf(DATA))
    response = client.post(
        "/v1/reports",
        headers=merchant_a,
        json={"verification_id": verification["id"], "reason": "payment_not_received"},
    )
    assert response.status_code == 201
    assert db.scalars(select(Report.iban_hmac)).one() == iban_hmac(DATA.source_iban)


def test_reports_are_listed_per_merchant(client, merchant_a, merchant_b):
    report_iban(client, merchant_a)
    assert len(client.get("/v1/reports", headers=merchant_a).json()) == 1
    assert client.get("/v1/reports", headers=merchant_b).json() == []


def test_single_merchant_never_makes_high_risk(client, merchant_a, db, rules):
    for _ in range(5):
        report_iban(client, merchant_a)
    reputation = db.get(IbanReputation, iban_hmac(IBAN))
    assert reputation.valid_reports == 5
    assert reputation.distinct_merchants == 1
    assert reputation.score <= rules.section("reputation")["single_merchant_cap"]


def test_reputation_grows_with_distinct_merchants(client, merchant_a, merchant_b, db):
    report_iban(client, merchant_a)
    single = db.get(IbanReputation, iban_hmac(IBAN)).score
    report_iban(client, merchant_b)
    db.expire_all()
    reputation = db.get(IbanReputation, iban_hmac(IBAN))
    assert reputation.distinct_merchants == 2
    assert reputation.score > single


def test_reputation_decays_with_time(client, merchant_a, merchant_b, db, rules):
    report_iban(client, merchant_a)
    report_iban(client, merchant_b)
    target = iban_hmac(IBAN)
    now_score, _, _ = compute_reputation(db, rules, target)
    half_life = rules.section("reputation")["half_life_days"]
    later = datetime.now(UTC) + timedelta(days=half_life)
    later_score, _, _ = compute_reputation(db, rules, target, later)
    assert 0 < later_score < now_score


def test_reputation_enters_only_as_signal(client, merchant_a, merchant_b, db, rules):
    report_iban(client, merchant_a, DATA.source_iban)
    report_iban(client, merchant_b, DATA.source_iban)
    signals = reputation_signals(db, rules, iban_hmac(DATA.source_iban))
    assert [s.code for s in signals] == ["IBAN_REPUTATION"]
    assert reputation_signals(db, rules, None) == []

    result = upload_and_process(
        client, merchant_a, make_pdf(ReceiptData(reference="TST0000077777"))
    )
    assert "IBAN_REPUTATION" in {s["code"] for s in result["signals"]}
    assert result["verdict"] == "consistent"


def test_dispute_flow_with_admin_decision(client, merchant_a, merchant_b, admin, db):
    verification = suspicious_verification(client, merchant_a)
    client.post(
        "/v1/reports",
        headers=merchant_a,
        json={"verification_id": verification["id"], "reason": "fake_receipt"},
    )
    report_iban(client, merchant_b, DATA.source_iban)
    target = iban_hmac(DATA.source_iban)
    before = db.get(IbanReputation, target).score

    body = {"verification_id": verification["id"], "reason": "O cliente mostrou o extracto."}
    created = client.post("/v1/disputes", headers=merchant_a, json=body)
    assert created.status_code == 201
    dispute_id = created.json()["id"]
    assert client.post("/v1/disputes", headers=merchant_a, json=body).status_code == 409
    assert client.get(f"/v1/disputes/{dispute_id}", headers=merchant_b).status_code == 404

    assert client.post(f"/v1/admin/disputes/{dispute_id}/review", headers=admin).status_code == 200
    decision = {"status": "accepted", "decision": "Extracto confirmado pelo banco."}
    decided = client.post(f"/v1/admin/disputes/{dispute_id}/decide", headers=admin, json=decision)
    assert decided.status_code == 200
    assert decided.json()["status"] == "accepted"
    again = client.post(f"/v1/admin/disputes/{dispute_id}/decide", headers=admin, json=decision)
    assert again.status_code == 409

    db.expire_all()
    statuses = db.scalars(select(Report.status).order_by(Report.created_at)).all()
    assert statuses == ["annulled", "valid"]
    assert db.get(IbanReputation, target).score < before

    history = client.get(f"/v1/disputes/{dispute_id}", headers=merchant_a).json()["history"]
    assert [entry["status"] for entry in history] == ["open", "in_review", "accepted"]


def test_only_suspicious_or_reused_can_be_disputed(client, merchant_a):
    verification = upload_and_process(client, merchant_a, make_pdf(DATA))
    body = {"verification_id": verification["id"], "reason": "Quero contestar isto."}
    assert client.post("/v1/disputes", headers=merchant_a, json=body).status_code == 422


def test_rejected_dispute_keeps_reports(client, merchant_a, admin, db):
    verification = suspicious_verification(client, merchant_a)
    client.post(
        "/v1/reports",
        headers=merchant_a,
        json={"verification_id": verification["id"], "reason": "fake_receipt"},
    )
    body = {"verification_id": verification["id"], "reason": "Contesto o resultado."}
    dispute_id = client.post("/v1/disputes", headers=merchant_a, json=body).json()["id"]
    decision = {"status": "rejected", "decision": "Sem provas suficientes."}
    client.post(f"/v1/admin/disputes/{dispute_id}/decide", headers=admin, json=decision)
    db.expire_all()
    assert db.scalars(select(Report.status)).all() == ["valid"]


def test_admin_routes_need_admin(client, merchant_a, admin):
    assert client.get("/v1/admin/disputes", headers=merchant_a).status_code == 403
    assert client.get("/v1/admin/disputes").status_code == 401
    assert client.get("/v1/admin/disputes", headers=admin).status_code == 200
    assert (
        client.post(
            "/v1/reports", headers=admin, json={"iban": IBAN, "reason": "other"}
        ).status_code
        == 403
    )


def test_public_dispute_for_iban_holder(client, admin, merchant_a):
    report_iban(client, merchant_a)
    body = {
        "iban": IBAN,
        "contact": "+244 923 111 222",
        "reason": "Nunca enviei comprovativos falsos.",
    }
    created = client.post("/v1/public/disputes", json=body)
    assert created.status_code == 201
    assert set(created.json()) == {"id", "status"}
    assert client.post("/v1/public/disputes", json=body).status_code == 409

    listed = client.get("/v1/admin/disputes?status=open", headers=admin).json()
    assert listed[0]["target_kind"] == "iban"
    assert listed[0]["iban_masked"].endswith(IBAN[-4:])
    assert IBAN not in str(listed)


def test_public_dispute_is_rate_limited(client):
    body = {"iban": "AO06000000000000000000000", "contact": "+244 900", "reason": "motivo qualquer"}
    codes = [client.post("/v1/public/disputes", json=body).status_code for _ in range(4)]
    assert codes == [422, 422, 422, 429]


def test_accepted_iban_dispute_annuls_reports(client, merchant_a, merchant_b, admin, db):
    report_iban(client, merchant_a)
    report_iban(client, merchant_b)
    body = {"iban": IBAN, "contact": "titular@exemplo.ao", "reason": "Conta usada por terceiros."}
    dispute_id = client.post("/v1/public/disputes", json=body).json()["id"]
    decision = {"status": "accepted", "decision": "Titular identificado."}
    client.post(f"/v1/admin/disputes/{dispute_id}/decide", headers=admin, json=decision)
    db.expire_all()
    reputation = db.get(IbanReputation, iban_hmac(IBAN))
    assert reputation.score == 0 and reputation.valid_reports == 0


def test_annulled_reports_lower_merchant_reliability(
    client, merchant_a, merchant_b, admin, db, rules
):
    other_iban = make_iban(BANK_CODE, "0004", "00000066666")
    report_iban(client, merchant_a, other_iban)
    body = {
        "iban": other_iban,
        "contact": "titular@exemplo.ao",
        "reason": "Denúncia sem fundamento.",
    }
    dispute_id = client.post("/v1/public/disputes", json=body).json()["id"]
    decision = {"status": "accepted", "decision": "Denúncia anulada."}
    client.post(f"/v1/admin/disputes/{dispute_id}/decide", headers=admin, json=decision)

    report_iban(client, merchant_a)
    report_iban(client, merchant_b)
    score, _, _ = compute_reputation(db, rules, iban_hmac(IBAN))

    register(client, "5000000003", "c@loja-c.ao")
    merchant_c = login(client, "c@loja-c.ao")
    fresh_iban = make_iban(BANK_CODE, "0005", "00000077777")
    report_iban(client, merchant_c, fresh_iban)
    report_iban(client, merchant_b, fresh_iban)
    fresh, _, _ = compute_reputation(db, rules, iban_hmac(fresh_iban))
    assert score < fresh


def test_cli_creates_admin(database, monkeypatch, capsys):
    passwords = iter(["password-admin", "password-admin"])
    monkeypatch.setattr("getpass.getpass", lambda prompt: next(passwords))
    assert cli_main(["create-admin", "--email", "root@tcheka.ao"]) == 0
    assert "Admin criado" in capsys.readouterr().out

    monkeypatch.setattr("getpass.getpass", lambda prompt: "password-admin")
    assert cli_main(["create-admin", "--email", "ROOT@tcheka.ao"]) == 1
    monkeypatch.setattr("getpass.getpass", lambda prompt: "curta")
    assert cli_main(["create-admin", "--email", "outro@tcheka.ao"]) == 1


def test_admin_has_no_merchant(database, db):
    user = create_admin("x@tcheka.ao", "password-admin")
    assert user.merchant_id is None
    assert db.scalars(select(Merchant)).all() == []
