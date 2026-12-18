"""Linking Telegram users to their 42 accounts, and calling the 42 API
with each person's own token (refreshed when it runs out)."""

import time
from typing import Any

from .intra import IntraClient, TokenRejected, TokenSet
from .store import Account, Store

REFRESH_MARGIN = 120  # seconds before expiry


class NotLinked(Exception):
    """The person has not signed in with 42, or must sign in again."""


class Accounts:
    def __init__(self, store: Store, intra: IntraClient) -> None:
        self.store = store
        self.intra = intra

    async def link(self, telegram_id: int, tokens: TokenSet) -> Account:
        me = await self.intra.as_user(tokens.access_token, "GET", "/v2/me")
        old = await self.store.get(telegram_id)
        acc = Account(
            telegram_id=telegram_id,
            intra_id=int(me["id"]),
            login=str(me["login"]),
            access_token=tokens.access_token,
            refresh_token=tokens.refresh_token,
            expires_at=tokens.expires_at,
            notify=old.notify if old else True,
            synced=bool(old and old.synced and old.intra_id == int(me["id"])),
        )
        await self.store.save(acc)
        return acc

    async def get(self, telegram_id: int) -> Account:
        acc = await self.store.get(telegram_id)
        if acc is None or acc.broken:
            raise NotLinked()
        return acc

    async def _fresh(self, acc: Account, force: bool = False) -> Account:
        if not force and acc.expires_at - REFRESH_MARGIN > time.time():
            return acc
        try:
            tokens = await self.intra.refresh(acc.refresh_token)
        except TokenRejected as err:
            raise NotLinked() from err
        acc.access_token = tokens.access_token
        acc.refresh_token = tokens.refresh_token
        acc.expires_at = tokens.expires_at
        await self.store.save(acc)
        return acc

    async def call(self, acc: Account, method: str, path: str,
                   params: dict[str, Any] | None = None,
                   data: dict[str, Any] | None = None) -> Any:
        acc = await self._fresh(acc)
        try:
            return await self.intra.as_user(acc.access_token, method, path,
                                            params=params, data=data)
        except TokenRejected:
            acc = await self._fresh(acc, force=True)
            return await self.intra.as_user(acc.access_token, method, path,
                                            params=params, data=data)

    async def upcoming_evals(self, acc: Account) -> list[dict[str, Any]]:
        data = await self.call(acc, "GET", "/v2/me/scale_teams",
                               params={"filter[future]": "true",
                                       "page[size]": 100})
        return sorted(list(data), key=lambda st: str(st.get("begin_at") or ""))

    async def slots(self, acc: Account) -> list[dict[str, Any]]:
        data = await self.call(acc, "GET", "/v2/me/slots",
                               params={"page[size]": 100})
        return sorted(list(data), key=lambda s: str(s.get("begin_at") or ""))

    async def campus_exams(self, acc: Account,
                           campus_id: int) -> list[dict[str, Any]]:
        # The 42 API docs mark this endpoint as needing a user token.
        data = await self.call(acc, "GET", f"/v2/campus/{campus_id}/exams",
                               params={"filter[future]": "true",
                                       "sort": "begin_at", "page[size]": 30})
        return list(data)

    async def open_slot(self, acc: Account, begin_iso: str,
                        end_iso: str) -> list[dict[str, Any]]:
        data = await self.call(acc, "POST", "/v2/slots", data={
            "slot[user_id]": acc.intra_id,
            "slot[begin_at]": begin_iso,
            "slot[end_at]": end_iso,
        })
        return list(data) if isinstance(data, list) else [data]

    async def delete_slot(self, acc: Account, slot_id: int) -> None:
        await self.call(acc, "DELETE", f"/v2/slots/{slot_id}")
