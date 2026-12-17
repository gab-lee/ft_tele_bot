from pathlib import Path

import httpx
from starlette.testclient import TestClient
from telegram.ext import Application

from ftbot.accounts import Accounts
from ftbot.config import Config
from ftbot.intra import IntraClient
from ftbot.secrets import Box
from ftbot.store import Store
from ftbot.web import build_web
from zoneinfo import ZoneInfo


def _web(tmp_path: Path) -> TestClient:
    config = Config(
        telegram_token="123:abc", ft_client_id="i", ft_client_secret="s",
        secret_key="0123456789abcdef", allowed_user_ids=frozenset(),
        default_login=None, database_url=None,
        public_url="https://x.onrender.com", webhook=True,
        webhook_secret="hook", port=8080, timezone=ZoneInfo("UTC"),
        poll_minutes=5, remind_minutes=30,
    )
    box = Box(config.secret_key)
    transport = httpx.MockTransport(lambda r: httpx.Response(500))
    intra = IntraClient("i", "s", http=httpx.AsyncClient(
        base_url="https://api.intra.42.fr", transport=transport))
    store = Store(box, None, sqlite_path=str(tmp_path / "db.sqlite3"))
    app = Application.builder().token(config.telegram_token).build()
    return TestClient(build_web(app, config, intra, Accounts(store, intra), box))


def test_health(tmp_path: Path) -> None:
    assert _web(tmp_path).get("/health").text == "ok"


def test_webhook_needs_secret(tmp_path: Path) -> None:
    resp = _web(tmp_path).post("/telegram", json={"update_id": 1})
    assert resp.status_code == 403


def test_callback_rejects_bad_state(tmp_path: Path) -> None:
    resp = _web(tmp_path).get("/oauth/callback?code=x&state=1.2.forged")
    assert resp.status_code == 400
    assert "Link expired" in resp.text
