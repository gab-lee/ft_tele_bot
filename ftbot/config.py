"""Read settings from environment variables (or a local .env file)."""

import hashlib
import os
import re
from dataclasses import dataclass
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dotenv import load_dotenv


class ConfigError(Exception):
    """Raised when a required setting is missing or wrong."""


@dataclass(frozen=True)
class Config:
    telegram_token: str
    ft_client_id: str
    ft_client_secret: str
    secret_key: str
    # Empty: anyone who signs in with 42 can use the bot.
    allowed_user_ids: frozenset[int]
    default_login: str | None
    database_url: str | None
    # Public address of this service, used for the 42 sign-in redirect.
    public_url: str
    # Webhook mode (for hosts that sleep, such as Render's free tier).
    # False means long polling.
    webhook: bool
    webhook_secret: str
    port: int
    timezone: ZoneInfo
    poll_minutes: int
    remind_minutes: int

    @property
    def redirect_uri(self) -> str:
        return f"{self.public_url}/oauth/callback"


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ConfigError(f"Missing environment variable {name}")
    return value


def _int(name: str, default: int, low: int, high: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as err:
        raise ConfigError(f"{name} must be a whole number") from err
    if not low <= value <= high:
        raise ConfigError(f"{name} must be between {low} and {high}")
    return value


_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{1,256}$")


def telegram_secret(raw: str) -> str:
    """Telegram allows only A-Z, a-z, 0-9, _ and - (1 to 256 chars).

    Render's generated values are base64 (with + / =), so anything else is
    hashed into a 64-character hex string that Telegram accepts.
    """
    if _TOKEN_RE.match(raw):
        return raw
    return hashlib.sha256(raw.encode()).hexdigest()


def _parse_ids(raw: str) -> frozenset[int]:
    ids = set()
    for part in raw.split(","):
        part = part.strip()
        if part:
            if not part.isdigit():
                raise ConfigError("ALLOWED_USER_IDS must be numbers")
            ids.add(int(part))
    return frozenset(ids)


def load_config() -> Config:
    load_dotenv()
    port = _int("PORT", 8080, 1, 65535)
    base_url = (
        os.environ.get("WEBHOOK_URL", "").strip()
        or os.environ.get("RENDER_EXTERNAL_URL", "").strip()
    ).rstrip("/")
    secret_key = _required("SECRET_KEY")
    if len(secret_key) < 16:
        raise ConfigError("SECRET_KEY must be at least 16 characters")
    webhook_secret = os.environ.get("WEBHOOK_SECRET", "").strip() or (
        hashlib.sha256(f"telegram:{secret_key}".encode()).hexdigest()
    )
    tz_name = os.environ.get("BOT_TIMEZONE", "").strip() or "Asia/Singapore"
    try:
        tz = ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError) as err:
        raise ConfigError(f"Unknown BOT_TIMEZONE {tz_name}") from err
    return Config(
        telegram_token=_required("TELEGRAM_BOT_TOKEN"),
        ft_client_id=_required("FT_CLIENT_ID"),
        ft_client_secret=_required("FT_CLIENT_SECRET"),
        secret_key=secret_key,
        allowed_user_ids=_parse_ids(os.environ.get("ALLOWED_USER_IDS", "")),
        default_login=os.environ.get("FT_DEFAULT_LOGIN", "").strip() or None,
        database_url=os.environ.get("DATABASE_URL", "").strip() or None,
        public_url=base_url or f"http://localhost:{port}",
        webhook=bool(base_url),
        webhook_secret=telegram_secret(webhook_secret),
        port=port,
        timezone=tz,
        poll_minutes=_int("POLL_MINUTES", 5, 1, 60),
        remind_minutes=_int("REMIND_MINUTES", 30, 0, 240),
    )
