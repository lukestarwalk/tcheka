import logging
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import func, select

from app.models import Alert, AuditLog, Fingerprint, Job, Signal, Verification
from scripts.make_samples import (
    ReceiptData,
    add_incremental_update,
    format_iban,
    make_iban,
    make_pdf,
)

from conftest import process_all, upload, upload_and_process

DATA = ReceiptData(
    reference="TST0000012345", amount_cents=12_500_000, source_name="Ana Maria Silva"
)


def test_upload_returns_202_and_queues_job(client, db, merchant_a):
    response = upload(client, merchant_a, make_pdf(DATA))
    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "pending"
    assert body["verdict"] is None and body["result"] is None
    assert body["file_kind"] == "pdf"
    assert db.scalar(select(func.count()).select_from(Job)) == 1
    stored = db.get(Verification, body["id"])
    assert Path(stored.file_path).exists()
    assert Path(stored.file_path).name != "c.pdf"
    assert stored.file_expires_at > datetime.now(UTC) + timedelta(days=29)


def test_genuine_pdf_is_consistent_with_reasons(client, merchant_a):
    result = upload_and_process(client, merchant_a, make_pdf(DATA))
    assert result["status"] == "done"
    assert result["verdict"] == "consistent"
    assert result["result"] == "clear"
    assert result["rules_version"] == "0.1"
    assert result["reasons"] == []
    assert result["fields"]["bank_name"] == "BFT"
    assert result["fields"]["amount_cents"] == 12_500_000


def test_fields_are_minimized(client, db, merchant_a):
    result = upload_and_process(client, merchant_a, make_pdf(DATA))
    fields = result["fields"]
    assert fields["reference_last4"] == "••••2345"
    assert fields["source_name_initials"] == "A. M. S."
    assert fields["dest_iban_masked"].startswith("AO") and "•" in fields["dest_iban_masked"]
    stored = str(db.get(Verification, result["id"]).fields)
    for personal in [DATA.reference, "Ana Maria Silva", DATA.source_iban, DATA.dest_iban]:
        assert personal not in stored
        assert personal not in str(result)
    fingerprints = db.scalars(select(Fingerprint.value)).all()
    assert all(DATA.reference not in value for value in fingerprints)


def test_tampered_pdf_is_suspicious_with_portuguese_reasons(client, merchant_a):
    result = upload_and_process(client, merchant_a, make_pdf(DATA, tamper="font"))
    assert result["verdict"] == "suspicious"
    assert result["result"] == "irregular"
    assert result["reasons"][0] == (
        "Um campo do comprovativo tem caracteres com uma fonte diferente da dos restantes."
    )
    assert "FONT_MISMATCH_IN_FIELD" in {s["code"] for s in result["signals"]}


def test_edited_pdf_reasons_ordered_by_strength(client, merchant_a):
    pdf = add_incremental_update(make_pdf(DATA, producer="iLovePDF"))
    result = upload_and_process(client, merchant_a, pdf)
    assert result["verdict"] == "suspicious"
    weights = {s["message"]: s["weight"] * s["confidence"] for s in result["signals"]}
    ranked = [weights[reason] for reason in result["reasons"]]
    assert ranked == sorted(ranked, reverse=True)


def test_unknown_bank_is_unreadable_and_inconclusive(client, merchant_a):
    from app.pdf_writer import SimplePdf

    pdf = SimplePdf()
    pdf.text(50, 50, "Um documento qualquer sem banco conhecido")
    result = upload_and_process(client, merchant_a, pdf.build())
    assert result["status"] == "unreadable"
    assert result["verdict"] is None
    assert result["result"] == "inconclusive"
    assert (
        result["failure_reason"] == "Não foi possível identificar o banco emissor do comprovativo."
    )


def test_beneficiary_and_expected_amount(client, merchant_a):
    other = make_iban("9999", "0003", "00000011111")
    client.post("/v1/merchant/accounts", headers=merchant_a, json={"iban": other})
    result = upload_and_process(client, merchant_a, make_pdf(DATA), expected_amount=1)
    found = {s["code"] for s in result["signals"]}
    assert {"BENEFICIARY_NOT_REGISTERED", "EXPECTED_AMOUNT_MISMATCH"} <= found
    assert result["verdict"] == "suspicious"


def test_expected_account_must_belong_to_merchant(client, merchant_a, merchant_b):
    account = client.post(
        "/v1/merchant/accounts", headers=merchant_b, json={"iban": DATA.dest_iban}
    ).json()
    response = upload(client, merchant_a, make_pdf(DATA), expected_account_id=account["id"])
    assert response.status_code == 404


def test_registered_destination_gives_no_beneficiary_signal(client, merchant_a):
    client.post(
        "/v1/merchant/accounts", headers=merchant_a, json={"iban": format_iban(DATA.dest_iban)}
    )
    result = upload_and_process(client, merchant_a, make_pdf(DATA))
    assert "BENEFICIARY_NOT_REGISTERED" not in {s["code"] for s in result["signals"]}


def test_invalid_files_are_rejected(client, merchant_a):
    response = upload(client, merchant_a, b"GIF89a....", name="c.pdf")
    assert response.status_code == 422
    assert response.json() == {"detail": "Formato não suportado. Envie um PDF, PNG ou JPG."}


def test_too_large_file_is_413(client, merchant_a, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "max_upload_mb", 0)
    response = upload(client, merchant_a, make_pdf(DATA))
    assert response.status_code == 413


def test_upload_requires_merchant_user(client):
    assert upload(client, {}, make_pdf(DATA)).status_code == 401


def test_resend_same_file_same_merchant_returns_previous_result(client, db, merchant_a):
    first = upload_and_process(client, merchant_a, make_pdf(DATA, tamper="font"))
    pdf = make_pdf(DATA, tamper="font")
    second = upload(client, merchant_a, pdf).json()
    assert second["duplicate_of"] == first["id"]
    assert second["status"] == "done"
    assert second["verdict"] == first["verdict"]
    assert second["reasons"] == first["reasons"]
    assert db.scalar(select(func.count()).select_from(Job).where(Job.status == "queued")) == 0


def test_same_receipt_in_other_merchant_is_reused(client, db, merchant_a, merchant_b):
    first = upload_and_process(client, merchant_a, make_pdf(DATA))
    # Ficheiro diferente (outro produtor), mesma referência.
    second = upload_and_process(client, merchant_b, make_pdf(DATA, producer="BFT Sistema 2"))
    assert second["verdict"] == "reused"
    assert second["result"] == "irregular"
    message = second["reasons"][0]
    assert message.startswith("Este comprovativo já foi apresentado noutro estabelecimento em ")
    assert "5000000001" not in str(second) and "loja-a" not in str(second)

    alerts = client.get("/v1/alerts", headers=merchant_a).json()
    assert len(alerts) == 1
    assert alerts[0]["verification_id"] == first["id"]
    assert client.get("/v1/alerts", headers=merchant_b).json() == []


def test_same_reference_same_merchant_is_resend_not_fraud(client, merchant_a):
    first = upload_and_process(client, merchant_a, make_pdf(DATA))
    second = upload_and_process(client, merchant_a, make_pdf(DATA, producer="BFT Sistema 2"))
    assert second["verdict"] == "consistent"
    assert second["duplicate_of"] == first["id"]


def test_alert_can_be_marked_read_only_by_owner(client, merchant_a, merchant_b):
    upload_and_process(client, merchant_a, make_pdf(DATA))
    upload_and_process(client, merchant_b, make_pdf(DATA, producer="outro"))
    alert_id = client.get("/v1/alerts", headers=merchant_a).json()[0]["id"]
    assert client.post(f"/v1/alerts/{alert_id}/read", headers=merchant_b).status_code == 404
    assert client.post(f"/v1/alerts/{alert_id}/read", headers=merchant_a).status_code == 204
    assert client.get("/v1/alerts", headers=merchant_a).json()[0]["read_at"] is not None


def test_same_capture_with_reference_changed_is_suspicious(client, merchant_a):
    upload_and_process(client, merchant_a, make_pdf(DATA))
    edited = replace(DATA, reference="TST0000099999")
    result = upload_and_process(client, merchant_a, make_pdf(edited))
    assert result["verdict"] == "suspicious"
    assert result["duplicate_of"] is None
    assert "PHASH_NEAR_DIFFERENT_DATA" in {s["code"] for s in result["signals"]}


def test_other_transactions_of_same_bank_are_not_flagged(client, merchant_a):
    upload_and_process(client, merchant_a, make_pdf(DATA))
    other = ReceiptData(
        reference="TST0000099999", amount_cents=4_000_000, source_name=DATA.source_name
    )
    result = upload_and_process(client, merchant_a, make_pdf(other))
    assert result["verdict"] == "consistent"


def test_history_pagination_and_filters(client, merchant_a, merchant_b):
    # Valores distintos: transacções diferentes, não reenvios nem a mesma captura editada.
    for i in range(3):
        data = ReceiptData(reference=f"TST000000000{i}", amount_cents=1_000_000 + i * 10_000)
        upload_and_process(client, merchant_a, make_pdf(data))
    tampered = ReceiptData(reference="TST0000000009", amount_cents=2_000_000)
    upload_and_process(client, merchant_a, make_pdf(tampered, tamper="font"))
    other = ReceiptData(reference="TST0000000008", amount_cents=3_000_000)
    upload_and_process(client, merchant_b, make_pdf(other))

    page = client.get("/v1/verifications?page=1&page_size=3", headers=merchant_a).json()
    assert page["total"] == 4 and len(page["items"]) == 3
    second = client.get("/v1/verifications?page=2&page_size=3", headers=merchant_a).json()
    assert len(second["items"]) == 1
    suspicious = client.get("/v1/verifications?verdict=suspicious", headers=merchant_a).json()
    assert suspicious["total"] == 1
    future = (datetime.now(UTC) + timedelta(days=1)).isoformat().replace("+00:00", "Z")
    assert (
        client.get(f"/v1/verifications?date_from={future}", headers=merchant_a).json()["total"] == 0
    )
    bad = client.get("/v1/verifications?page_size=500", headers=merchant_a)
    assert bad.status_code == 422


def test_merchant_isolation_on_verifications(client, merchant_a, merchant_b):
    verification = upload_and_process(client, merchant_b, make_pdf(DATA))
    path = f"/v1/verifications/{verification['id']}"
    assert client.get(path, headers=merchant_a).status_code == 404
    assert client.get(f"{path}/record", headers=merchant_a).status_code == 404
    assert client.get(f"{path}/ela-map", headers=merchant_a).status_code == 404
    assert client.delete(path, headers=merchant_a).status_code == 404
    assert client.get("/v1/verifications", headers=merchant_a).json()["total"] == 0
    assert client.get(path, headers=merchant_b).status_code == 200


def test_delete_removes_file_and_fields_but_keeps_fingerprints(client, db, merchant_a):
    verification = upload_and_process(client, merchant_a, make_pdf(DATA))
    file_path = db.get(Verification, verification["id"]).file_path
    db.expire_all()

    response = client.delete(f"/v1/verifications/{verification['id']}", headers=merchant_a)
    assert response.status_code == 204
    assert not Path(file_path).exists()
    assert db.get(Verification, verification["id"]) is None
    assert db.scalar(select(func.count()).select_from(Signal)) == 0
    kinds = set(db.scalars(select(Fingerprint.kind)))
    assert {"file_sha256", "ref_hmac"} <= kinds
    actions = db.scalars(select(AuditLog.action)).all()
    assert "verification_deleted" in actions


def test_delete_pending_verification_cancels_job(client, db, merchant_a):
    pending = upload(client, merchant_a, make_pdf(DATA)).json()
    assert (
        client.delete(f"/v1/verifications/{pending['id']}", headers=merchant_a).status_code == 204
    )
    assert db.scalar(select(func.count()).select_from(Job)) == 0
    assert process_all() == 0


def test_reuse_still_detected_after_original_deleted(client, merchant_a, merchant_b):
    first = upload_and_process(client, merchant_a, make_pdf(DATA))
    client.delete(f"/v1/verifications/{first['id']}", headers=merchant_a)
    second = upload_and_process(client, merchant_b, make_pdf(DATA, producer="outro"))
    assert second["verdict"] == "reused"


def test_download_record(client, merchant_a):
    pending = upload(client, merchant_a, make_pdf(DATA)).json()
    path = f"/v1/verifications/{pending['id']}/record"
    assert client.get(path, headers=merchant_a).status_code == 409
    process_all()
    response = client.get(path, headers=merchant_a)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert "attachment" in response.headers["content-disposition"]

    from app.pipeline.extract.pdf_text import extract_pdf_words

    text, _ = extract_pdf_words(response.content)
    assert pending["id"] in text
    assert "Sem divergências detectadas" in text
    assert "125.000,00 Kz" in text
    assert "não confirma que o dinheiro entrou na conta" in text
    assert DATA.reference not in text


def test_ela_map_missing_for_pdf(client, merchant_a):
    verification = upload_and_process(client, merchant_a, make_pdf(DATA))
    response = client.get(f"/v1/verifications/{verification['id']}/ela-map", headers=merchant_a)
    assert response.status_code == 404
    assert response.json() == {"detail": "Mapa ELA não disponível."}


def test_processing_logs_have_no_personal_data(client, merchant_a, caplog):
    with caplog.at_level(logging.DEBUG):
        upload_and_process(client, merchant_a, make_pdf(DATA))
    for personal in [DATA.reference, "Ana Maria Silva", DATA.source_iban, DATA.dest_iban]:
        assert personal not in caplog.text


def test_operator_can_upload_and_owner_sees_it(client, merchant_a):
    client.post(
        "/v1/merchant/operators",
        headers=merchant_a,
        json={"email": "caixa@loja-a.ao", "password": "password-operador"},
    )
    from conftest import login

    operator = login(client, "caixa@loja-a.ao", "password-operador")
    verification = upload_and_process(client, operator, make_pdf(DATA))
    assert (
        client.get(f"/v1/verifications/{verification['id']}", headers=merchant_a).status_code == 200
    )


def test_alerts_table_starts_empty(db):
    assert db.scalar(select(func.count()).select_from(Alert)) == 0
