from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    env: str = "dev"
    database_url: str

    jwt_secret: str = Field(min_length=32)
    access_token_minutes: int = 15
    refresh_token_days: int = 30

    # Segredos separados: se um vazar, os HMAC do outro tipo continuam protegidos.
    ref_pepper: str = Field(min_length=32)
    iban_pepper: str = Field(min_length=32)

    storage_dir: Path = Path("storage")
    max_upload_mb: int = 10
    max_pdf_pages: int = 3
    max_image_pixels: int = 25_000_000
    file_retention_days: int = 30

    cors_origins: list[str] = ["http://localhost:5173"]
    timezone: str = "Africa/Luanda"

    login_rate_limit: str = "5/minute"
    register_rate_limit: str = "3/minute"
    public_dispute_rate_limit: str = "3/hour"

    rules_path: Path = BASE_DIR / "config" / "rules.yaml"
    templates_dir: Path = BASE_DIR / "app" / "pipeline" / "banks" / "templates"
    trust_dir: Path = BASE_DIR / "config" / "trust"

    worker_poll_seconds: float = 2.0
    job_max_attempts: int = 3
    job_lock_minutes: int = 10
    retention_interval_minutes: int = 60

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def is_prod(self) -> bool:
        return self.env == "prod"


@lru_cache
def get_settings() -> Settings:
    return Settings()
