import pytest

from ftbot.config import ConfigError, load_config, telegram_secret

BASE = {
    "TELEGRAM_BOT_TOKEN": "t",
    "FT_CLIENT_ID": "i",
    "FT_CLIENT_SECRET": "s",
    "SECRET_KEY": "0123456789abcdef0123",
}
KEYS = ("WEBHOOK_URL", "RENDER_EXTERNAL_URL", "WEBHOOK_SECRET", "PORT",
        "ALLOWED_USER_IDS", "DATABASE_URL", "BOT_TIMEZONE", "POLL_MINUTES")


def _env(monkeypatch: pytest.MonkeyPatch, extra: dict[str, str]) -> None:
    monkeypatch.setattr("ftbot.config.load_dotenv", lambda: None)
    for key in KEYS + tuple(BASE):
        monkeypatch.delenv(key, raising=False)
    for key, value in {**BASE, **extra}.items():
        monkeypatch.setenv(key, value)


def test_polling_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    _env(monkeypatch, {})
    config = load_config()
    assert not config.webhook
    assert config.redirect_uri == "http://localhost:8080/oauth/callback"
    assert config.allowed_user_ids == frozenset()
    assert config.timezone.key == "Asia/Singapore"


def test_render_url_enables_webhook(monkeypatch: pytest.MonkeyPatch) -> None:
    _env(monkeypatch, {"RENDER_EXTERNAL_URL": "https://x.onrender.com/",
                       "PORT": "10000", "ALLOWED_USER_IDS": "1, 2"})
    config = load_config()
    assert config.webhook
    assert config.redirect_uri == "https://x.onrender.com/oauth/callback"
    assert config.port == 10000
    assert config.allowed_user_ids == frozenset({1, 2})
    # Without WEBHOOK_SECRET one is derived from SECRET_KEY.
    assert len(config.webhook_secret) == 64


def test_secret_key_required(monkeypatch: pytest.MonkeyPatch) -> None:
    _env(monkeypatch, {"SECRET_KEY": ""})
    with pytest.raises(ConfigError):
        load_config()


def test_bad_numbers_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    _env(monkeypatch, {"POLL_MINUTES": "0"})
    with pytest.raises(ConfigError):
        load_config()


def test_secret_made_telegram_safe() -> None:
    assert telegram_secret("abc_DEF-123") == "abc_DEF-123"
    fixed = telegram_secret("a+b/c==")
    assert len(fixed) == 64 and fixed.isalnum()
    assert fixed == telegram_secret("a+b/c==")
