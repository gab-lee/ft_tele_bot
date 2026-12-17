import pytest

from ftbot.config import ConfigError, load_config, telegram_secret

BASE = {
    "TELEGRAM_BOT_TOKEN": "t",
    "FT_CLIENT_ID": "i",
    "FT_CLIENT_SECRET": "s",
    "ALLOWED_USER_IDS": "1, 2",
}


def _env(monkeypatch: pytest.MonkeyPatch, extra: dict[str, str]) -> None:
    for key in ("WEBHOOK_URL", "RENDER_EXTERNAL_URL", "WEBHOOK_SECRET", "PORT"):
        monkeypatch.delenv(key, raising=False)
    for key, value in {**BASE, **extra}.items():
        monkeypatch.setenv(key, value)


def test_polling_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    _env(monkeypatch, {})
    config = load_config()
    assert config.webhook_base_url is None
    assert config.allowed_user_ids == frozenset({1, 2})


def test_render_url_enables_webhook(monkeypatch: pytest.MonkeyPatch) -> None:
    _env(monkeypatch, {"RENDER_EXTERNAL_URL": "https://x.onrender.com/",
                       "WEBHOOK_SECRET": "abc", "PORT": "10000"})
    config = load_config()
    assert config.webhook_base_url == "https://x.onrender.com"
    assert config.port == 10000


def test_webhook_needs_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    _env(monkeypatch, {"WEBHOOK_URL": "https://example.org"})
    with pytest.raises(ConfigError):
        load_config()


def test_secret_made_telegram_safe() -> None:
    assert telegram_secret("abc_DEF-123") == "abc_DEF-123"
    fixed = telegram_secret("a+b/c==")
    assert len(fixed) == 64 and fixed.isalnum()
    assert fixed == telegram_secret("a+b/c==")
