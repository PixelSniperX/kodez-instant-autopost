"""Configuration loading and validation for KODEZ Instant AutoPost Button Bot."""
from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent

BOT_NAME = "KODEZ Instant AutoPost Button Bot"
BRAND_TAGLINE = "Build. Automate. Scale."

_TOKEN_RE = re.compile(r"^\d{6,}:[A-Za-z0-9_-]{30,}$")


class ConfigError(RuntimeError):
    """Raised when the environment configuration is missing or invalid."""


@dataclass(frozen=True, slots=True)
class Settings:
    bot_token: str
    admin_ids: tuple[int, ...]
    db_path: Path
    default_channel: str | None
    log_level: str
    stale_message_seconds: int


def _parse_admin_ids(raw: str) -> tuple[int, ...]:
    ids: list[int] = []
    for part in re.split(r"[,\s;]+", raw.strip()):
        if not part:
            continue
        try:
            value = int(part)
        except ValueError:
            raise ConfigError(f"ADMIN_IDS contains a non-numeric value: {part!r}") from None
        if value <= 0:
            raise ConfigError("ADMIN_IDS must contain positive Telegram user IDs only.")
        if value not in ids:
            ids.append(value)
    if not ids:
        raise ConfigError("ADMIN_IDS must contain at least one Telegram user ID.")
    return tuple(ids)


def load_settings() -> Settings:
    """Load settings from the environment (and the .env file next to this module)."""
    load_dotenv(BASE_DIR / ".env")

    token = os.getenv("BOT_TOKEN", "").strip()
    if not _TOKEN_RE.match(token):
        raise ConfigError("BOT_TOKEN is missing or malformed. Set it in the .env file.")

    admin_ids = _parse_admin_ids(os.getenv("ADMIN_IDS", ""))

    db_raw = os.getenv("DB_PATH", "data/kodez.db").strip() or "data/kodez.db"
    db_path = Path(db_raw)
    if not db_path.is_absolute():
        db_path = BASE_DIR / db_path

    default_channel = os.getenv("DEFAULT_CHANNEL", "").strip() or None

    log_level = os.getenv("LOG_LEVEL", "INFO").strip().upper()
    if log_level not in logging.getLevelNamesMapping():
        raise ConfigError(f"LOG_LEVEL is invalid: {log_level!r}")

    try:
        stale = int(os.getenv("STALE_MESSAGE_SECONDS", "600").strip() or "600")
    except ValueError:
        raise ConfigError("STALE_MESSAGE_SECONDS must be an integer.") from None
    if stale < 0:
        raise ConfigError("STALE_MESSAGE_SECONDS must be 0 or greater.")

    return Settings(
        bot_token=token,
        admin_ids=admin_ids,
        db_path=db_path,
        default_channel=default_channel,
        log_level=log_level,
        stale_message_seconds=stale,
    )
