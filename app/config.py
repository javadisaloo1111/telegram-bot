"""Application configuration loaded from environment / .env via Pydantic Settings."""
from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", case_sensitive=False
    )

    bot_token: str = Field(default="", validation_alias="BOT_TOKEN")
    bot_username: str = Field(default="", validation_alias="BOT_USERNAME")
    super_admin_ids: str = Field(default="", validation_alias="SUPER_ADMIN_IDS")
    secret_key: str = Field(default="", validation_alias="SECRET_KEY")

    database_url: str = Field(
        default="postgresql+asyncpg://booking:booking@localhost:5432/booking",
        validation_alias="DATABASE_URL",
    )
    redis_url: str = Field(default="redis://localhost:6379/0", validation_alias="REDIS_URL")
    timezone: str = Field(default="Asia/Tehran", validation_alias="TIMEZONE")
    environment: Literal["development", "testing", "production"] = Field(
        default="development", validation_alias="ENVIRONMENT"
    )
    log_level: str = Field(default="INFO", validation_alias="LOG_LEVEL")
    log_dir: str = Field(default="logs", validation_alias="LOG_DIR")

    delivery_mode: Literal["polling", "webhook"] = Field(
        default="polling", validation_alias="DELIVERY_MODE"
    )
    webhook_url: str = Field(default="", validation_alias="WEBHOOK_URL")
    webhook_secret: str = Field(default="", validation_alias="WEBHOOK_SECRET")
    webhook_host: str = Field(default="0.0.0.0", validation_alias="WEBHOOK_HOST")
    webhook_port: int = Field(default=8080, validation_alias="WEBHOOK_PORT")

    maintenance_mode: bool = Field(default=False, validation_alias="MAINTENANCE_MODE")
    default_locale: str = Field(default="fa", validation_alias="DEFAULT_LOCALE")
    broadcast_rate_per_second: float = Field(default=25.0, validation_alias="BROADCAST_RATE_PER_SECOND")
    max_upload_bytes: int = Field(default=10 * 1024 * 1024, validation_alias="MAX_UPLOAD_BYTES")
    rate_limit_per_second: float = Field(default=3.0, validation_alias="RATE_LIMIT_PER_SECOND")
    rate_limit_burst: int = Field(default=12, validation_alias="RATE_LIMIT_BURST")

    @field_validator("super_admin_ids", mode="after")
    @classmethod
    def validate_admin_ids(cls, value: str) -> str:
        parts = [p.strip() for p in value.split(",") if p.strip()]
        for part in parts:
            if not part.isdigit() or int(part) <= 0:
                raise ValueError("SUPER_ADMIN_IDS must contain only positive numeric Telegram IDs")
        return ",".join(parts)

    @property
    def admin_ids(self) -> frozenset[int]:
        return frozenset(int(p) for p in self.super_admin_ids.split(",") if p.strip())

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def hmac_key(self) -> bytes:
        # In production an explicitly configured SECRET_KEY is mandatory.
        if self.is_production and (len(self.secret_key) < 32):
            raise RuntimeError("SECRET_KEY of at least 32 chars is required in production")
        return (self.secret_key or "dev-only-insecure-secret-change-me-please").encode()

    @property
    def async_database_url(self) -> str:
        url = self.database_url
        if url.startswith("postgres://"):
            return "postgresql+asyncpg://" + url[len("postgres://"):]
        if url.startswith("postgresql://") and "+asyncpg" not in url:
            return "postgresql+asyncpg://" + url[len("postgresql://"):]
        return url


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
