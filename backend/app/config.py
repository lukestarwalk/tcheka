from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    env: str = "dev"
    database_url: str = "postgresql+psycopg://tcheka:tcheka@localhost:5432/tcheka"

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

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
