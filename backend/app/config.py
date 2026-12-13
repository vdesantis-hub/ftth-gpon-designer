from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://ftth:ftth@localhost:5432/ftth"
    secret_key: str = "cambia-questa-chiave"
    access_token_minutes: int = 60 * 12
    cors_origins: list[str] = ["http://localhost:5173"]
    max_upload_mb: int = 50


@lru_cache
def get_settings() -> Settings:
    return Settings()
