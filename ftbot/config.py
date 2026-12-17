"""Read settings from environment variables (or a local .env file)."""

import os
from dataclasses import dataclass

from dotenv import load_dotenv


class ConfigError(Exception):
    """Raised when a required setting is missing."""


@dataclass(frozen=True)
class Config:
    telegram_token: str
    ft_client_id: str
    ft_client_secret: str
    allowed_user_ids: frozenset[int]
    default_login: str | None
    # Webhook mode (for hosts that sleep, such as Render's free tier).
    # Empty webhook_base_url means long polling.
    webhook_base_url: str | None
    webhook_secret: str | None
    port: int


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ConfigError(f"Missing environment variable {name}")
    return value


def _parse_ids(raw: str) -> frozenset[int]:
    ids = set()
    for part in raw.split(","):
        part = part.strip()
        if part:
            ids.add(int(part))
    return frozenset(ids)


def load_config() -> Config:
    load_dotenv()
    allowed = _parse_ids(_required("ALLOWED_USER_IDS"))
    if not allowed:
        raise ConfigError("ALLOWED_USER_IDS must list at least one id")
    default_login = os.environ.get("FT_DEFAULT_LOGIN", "").strip() or None
    base_url = (
        os.environ.get("WEBHOOK_URL", "").strip()
        or os.environ.get("RENDER_EXTERNAL_URL", "").strip()
        or None
    )
    secret = os.environ.get("WEBHOOK_SECRET", "").strip() or None
    if base_url and not secret:
        raise ConfigError("WEBHOOK_SECRET is required in webhook mode")
    return Config(
        telegram_token=_required("TELEGRAM_BOT_TOKEN"),
        ft_client_id=_required("FT_CLIENT_ID"),
        ft_client_secret=_required("FT_CLIENT_SECRET"),
        allowed_user_ids=allowed,
        default_login=default_login,
        webhook_base_url=base_url.rstrip("/") if base_url else None,
        webhook_secret=secret,
        port=int(os.environ.get("PORT", "8080")),
    )
