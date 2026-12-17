"""Where linked accounts live.

DATABASE_URL set: Postgres (for example a free Supabase or Neon database),
which survives restarts and Render's sleeps. Not set: a local SQLite file,
fine on your own computer but wiped whenever Render restarts the service.

Tokens are encrypted before they are written.

Everything is also kept in memory and read from there, so the database is
only touched on writes. That lets a free database (Neon's free plan, for
example, has a monthly compute allowance) sleep between writes.
"""

import asyncio
import sqlite3
import time
from dataclasses import dataclass, replace
from typing import Any

from .secrets import Box, DecryptError

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS users (
        telegram_id BIGINT PRIMARY KEY,
        intra_id BIGINT NOT NULL,
        login TEXT NOT NULL,
        access_token TEXT NOT NULL,
        refresh_token TEXT NOT NULL,
        expires_at DOUBLE PRECISION NOT NULL,
        notify BOOLEAN NOT NULL,
        synced BOOLEAN NOT NULL,
        updated_at DOUBLE PRECISION NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS seen (
        telegram_id BIGINT NOT NULL,
        key TEXT NOT NULL,
        created_at DOUBLE PRECISION NOT NULL,
        PRIMARY KEY (telegram_id, key)
    )""",
    """CREATE TABLE IF NOT EXISTS sent (
        telegram_id BIGINT NOT NULL,
        key TEXT NOT NULL,
        text TEXT NOT NULL,
        created_at DOUBLE PRECISION NOT NULL,
        PRIMARY KEY (telegram_id, key)
    )""",
]

COLUMNS = ("telegram_id, intra_id, login, access_token, refresh_token, "
           "expires_at, notify, synced, updated_at")


def with_ssl(url: str) -> str:
    """Hosted databases such as Supabase expect an encrypted connection."""
    local = "@localhost" in url or "@127.0.0.1" in url
    if "sslmode=" in url or local:
        return url
    return url + ("&" if "?" in url else "?") + "sslmode=require"


@dataclass
class Account:
    telegram_id: int
    intra_id: int
    login: str
    access_token: str
    refresh_token: str
    expires_at: float
    notify: bool = True
    # False until the first check, which records existing evaluations
    # without sending a message for each of them.
    synced: bool = False
    # True when the stored tokens could not be decrypted.
    broken: bool = False


class Store:
    def __init__(self, box: Box, database_url: str | None,
                 sqlite_path: str = "ftbot.sqlite3") -> None:
        self._box = box
        self._url = with_ssl(database_url) if database_url else None
        self._sqlite_path = sqlite_path
        self.persistent = bool(database_url)
        self._accounts: dict[int, Account] = {}
        self._seen: dict[int, set[str]] = {}

    # ---- low level --------------------------------------------------

    async def _run(self, sql: str, params: tuple[Any, ...] = (),
                   fetch: bool = False) -> list[tuple[Any, ...]]:
        if self._url:
            return await self._run_pg(sql.replace("?", "%s"), params, fetch)
        return await asyncio.to_thread(self._run_sqlite, sql, params, fetch)

    def _run_sqlite(self, sql: str, params: tuple[Any, ...],
                    fetch: bool) -> list[tuple[Any, ...]]:
        with sqlite3.connect(self._sqlite_path) as conn:
            cur = conn.execute(sql, params)
            return cur.fetchall() if fetch else []

    async def _run_pg(self, sql: str, params: tuple[Any, ...],
                      fetch: bool) -> list[tuple[Any, ...]]:
        import psycopg

        # One short connection per call: works with connection poolers and
        # lets a free database go to sleep between checks.
        assert self._url is not None
        async with await psycopg.AsyncConnection.connect(
            self._url, autocommit=True, prepare_threshold=None
        ) as conn:
            cur = await conn.execute(sql, params)
            return list(await cur.fetchall()) if fetch else []

    async def init(self) -> None:
        for statement in SCHEMA:
            await self._run(statement)
        rows = await self._run(f"SELECT {COLUMNS} FROM users", fetch=True)
        self._accounts = {int(r[0]): self._to_account(r) for r in rows}
        self._seen = {}
        for tid, key in await self._run("SELECT telegram_id, key FROM seen",
                                        fetch=True):
            self._seen.setdefault(int(tid), set()).add(str(key))

    # ---- accounts ---------------------------------------------------

    def _to_account(self, row: tuple[Any, ...]) -> Account:
        broken = False
        try:
            access = self._box.decrypt(row[3])
            refresh = self._box.decrypt(row[4])
        except DecryptError:
            access, refresh, broken = "", "", True
        return Account(
            telegram_id=int(row[0]), intra_id=int(row[1]), login=str(row[2]),
            access_token=access, refresh_token=refresh,
            expires_at=float(row[5]), notify=bool(row[6]),
            synced=bool(row[7]), broken=broken,
        )

    async def get(self, telegram_id: int) -> Account | None:
        acc = self._accounts.get(telegram_id)
        return replace(acc) if acc else None

    async def all(self) -> list[Account]:
        return [replace(acc) for acc in self._accounts.values()]

    async def save(self, acc: Account) -> None:
        await self._run(
            f"INSERT INTO users ({COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT (telegram_id) DO UPDATE SET "
            "intra_id = excluded.intra_id, login = excluded.login, "
            "access_token = excluded.access_token, "
            "refresh_token = excluded.refresh_token, "
            "expires_at = excluded.expires_at, notify = excluded.notify, "
            "synced = excluded.synced, updated_at = excluded.updated_at",
            (
                acc.telegram_id, acc.intra_id, acc.login,
                self._box.encrypt(acc.access_token),
                self._box.encrypt(acc.refresh_token),
                acc.expires_at, acc.notify, acc.synced, time.time(),
            ),
        )
        self._accounts[acc.telegram_id] = replace(acc, broken=False)

    async def delete(self, telegram_id: int) -> None:
        await self._run("DELETE FROM users WHERE telegram_id = ?",
                        (telegram_id,))
        await self._run("DELETE FROM seen WHERE telegram_id = ?",
                        (telegram_id,))
        await self._run("DELETE FROM sent WHERE telegram_id = ?",
                        (telegram_id,))
        self._accounts.pop(telegram_id, None)
        self._seen.pop(telegram_id, None)

    # ---- notifications already sent ---------------------------------

    async def seen(self, telegram_id: int) -> set[str]:
        return set(self._seen.get(telegram_id, set()))

    async def mark_seen(self, telegram_id: int, keys: list[str]) -> None:
        if not keys:
            return
        now = time.time()
        values = ", ".join("(?, ?, ?)" for _ in keys)
        params: list[Any] = []
        for key in keys:
            params += [telegram_id, key, now]
        await self._run(
            f"INSERT INTO seen (telegram_id, key, created_at) VALUES {values} "
            "ON CONFLICT DO NOTHING",
            tuple(params),
        )
        self._seen.setdefault(telegram_id, set()).update(keys)

    # ---- history of sent messages (for /catchup) -------------------

    async def add_sent(self, telegram_id: int, key: str, text: str) -> None:
        await self._run(
            "INSERT INTO sent (telegram_id, key, text, created_at) "
            "VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING",
            (telegram_id, key, self._box.encrypt(text), time.time()),
        )

    async def sent_since(self, telegram_id: int,
                         since: float) -> list[tuple[float, str]]:
        rows = await self._run(
            "SELECT created_at, text FROM sent WHERE telegram_id = ? "
            "AND created_at >= ? ORDER BY created_at",
            (telegram_id, since), fetch=True,
        )
        out = []
        for created, text in rows:
            try:
                out.append((float(created), self._box.decrypt(str(text))))
            except DecryptError:
                continue
        return out

    async def prune_seen(self, older_than_days: int = 30) -> None:
        """Daily clean-up. It always queries the database, which also counts
        as activity for free plans that pause idle projects (Supabase pauses
        after a week without any)."""
        cutoff = time.time() - older_than_days * 86400
        old = await self._run(
            "SELECT telegram_id, key FROM seen WHERE created_at < ?",
            (cutoff,), fetch=True,
        )
        await self._run("DELETE FROM sent WHERE created_at < ?", (cutoff,))
        if not old:
            return
        await self._run("DELETE FROM seen WHERE created_at < ?", (cutoff,))
        for tid, key in old:
            self._seen.get(int(tid), set()).discard(str(key))
