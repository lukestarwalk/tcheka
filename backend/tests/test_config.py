import pytest
from pydantic import ValidationError

from app.config import Settings

SECRET = "x" * 32


def make_settings(**overrides):
    values = {"jwt_secret": SECRET, "ref_pepper": SECRET, "iban_pepper": SECRET}
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_defaults():
    settings = make_settings()
    assert settings.max_upload_bytes == 10 * 1024 * 1024
    assert settings.max_pdf_pages == 3
    assert settings.file_retention_days == 30
    assert settings.timezone == "Africa/Luanda"


def test_reads_environment(monkeypatch):
    monkeypatch.setenv("MAX_UPLOAD_MB", "5")
    monkeypatch.setenv("CORS_ORIGINS", '["https://app.tcheka.ao"]')
    settings = make_settings()
    assert settings.max_upload_bytes == 5 * 1024 * 1024
    assert settings.cors_origins == ["https://app.tcheka.ao"]


def test_rejects_short_secret():
    with pytest.raises(ValidationError):
        make_settings(jwt_secret="curto")
