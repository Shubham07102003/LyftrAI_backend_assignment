import os
from dataclasses import dataclass
from functools import lru_cache
from typing import Optional


@dataclass(frozen=True)
class Settings:
    database_url: str
    webhook_secret: Optional[str]
    log_level: str


def _read_database_url() -> str:
    value = os.environ.get("DATABASE_URL")
    if not value:
        raise RuntimeError("DATABASE_URL environment variable is required")
    return value


def _read_secret() -> Optional[str]:
    secret = os.environ.get("WEBHOOK_SECRET")
    return secret if secret else None


def _read_log_level() -> str:
    return os.environ.get("LOG_LEVEL", "INFO").upper()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings(
        database_url=_read_database_url(),
        webhook_secret=_read_secret(),
        log_level=_read_log_level(),
    )


def reset_settings_cache() -> None:
    get_settings.cache_clear()  # type: ignore[attr-defined]
