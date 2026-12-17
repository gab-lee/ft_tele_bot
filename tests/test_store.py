import asyncio
from pathlib import Path

from ftbot.secrets import Box
from ftbot.store import Account, Store


def _account() -> Account:
    return Account(telegram_id=7, intra_id=99, login="someone",
                   access_token="acc", refresh_token="ref", expires_at=123.0)


def test_save_reload_and_encryption(tmp_path: Path) -> None:
    path = str(tmp_path / "db.sqlite3")

    async def run() -> None:
        store = Store(Box("one secret key value"), None, sqlite_path=path)
        await store.init()
        await store.save(_account())
        await store.mark_seen(7, ["new:1", "new:2"])

        # A fresh store (after a restart) reads it back from the file.
        again = Store(Box("one secret key value"), None, sqlite_path=path)
        await again.init()
        acc = await again.get(7)
        assert acc is not None and acc.login == "someone"
        assert acc.access_token == "acc" and not acc.broken
        assert await again.seen(7) == {"new:1", "new:2"}

        # With another key the tokens are unreadable, not crashing.
        other = Store(Box("another secret key"), None, sqlite_path=path)
        await other.init()
        broken = await other.get(7)
        assert broken is not None and broken.broken

        await again.delete(7)
        assert await again.get(7) is None

    asyncio.run(run())
    raw = Path(path).read_bytes()
    assert b"acc" not in raw.replace(b"access_token", b"")


def test_ssl_added_for_hosted_databases() -> None:
    from ftbot.store import with_ssl
    url = "postgresql://u:p@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres"
    assert with_ssl(url).endswith("?sslmode=require")
    assert with_ssl(url + "?sslmode=disable").endswith("sslmode=disable")
    assert with_ssl("postgresql://u:p@localhost/db") == "postgresql://u:p@localhost/db"


def test_sent_history_kept_encrypted(tmp_path: Path) -> None:
    path = str(tmp_path / "db.sqlite3")

    async def run() -> None:
        store = Store(Box("one secret key value"), None, sqlite_path=path)
        await store.init()
        await store.save(_account())
        await store.add_sent(7, "new:1", "New evaluation booked")
        await store.add_sent(7, "new:1", "duplicate ignored")
        history = await store.sent_since(7, 0)
        assert [text for _, text in history] == ["New evaluation booked"]
        assert await store.sent_since(7, history[0][0] + 1) == []
        await store.delete(7)
        assert await store.sent_since(7, 0) == []

    asyncio.run(run())
    assert b"New evaluation booked" not in Path(path).read_bytes()
