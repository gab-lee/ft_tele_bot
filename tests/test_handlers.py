import asyncio
from types import SimpleNamespace
from typing import Any, cast

from ftbot import handlers
from ftbot.accounts import NotLinked


class FakeAccounts:
    def __init__(self, linked: bool) -> None:
        self.linked = linked

    async def get(self, telegram_id: int) -> Any:
        if not self.linked:
            raise NotLinked()
        return SimpleNamespace(login="gab-lee", telegram_id=telegram_id)


def _run(func: Any, linked: bool) -> tuple[list[str], list[str]]:
    sent: list[str] = []
    ran: list[str] = []

    async def reply_text(text: str, **_: Any) -> None:
        sent.append(text)

    update: Any = SimpleNamespace(
        effective_user=SimpleNamespace(id=5),
        effective_chat=SimpleNamespace(type="private"),
        effective_message=SimpleNamespace(reply_text=reply_text),
    )
    context: Any = SimpleNamespace(
        bot_data={"accounts": FakeAccounts(linked)}, args=[])

    async def body(update: Any, context: Any) -> None:
        ran.append("yes")

    asyncio.run(func(body)(update, context))
    return sent, ran


def test_commands_need_sign_in() -> None:
    sent, ran = _run(handlers.guarded, linked=False)
    assert ran == []
    assert sent == [handlers.NOT_LINKED]


def test_signed_in_runs() -> None:
    sent, ran = _run(handlers.guarded, linked=True)
    assert ran == ["yes"] and sent == []


def test_open_commands_run_before_sign_in() -> None:
    sent, ran = _run(handlers.open_cmd, linked=False)
    assert ran == ["yes"]


def test_clear_deletes_back_from_message() -> None:
    deleted: list[list[int]] = []

    async def delete_messages(chat_id: int, ids: list[int]) -> None:
        assert chat_id == 9
        deleted.append(ids)

    update: Any = SimpleNamespace(
        effective_user=SimpleNamespace(id=5),
        effective_chat=SimpleNamespace(type="private", id=9),
        effective_message=SimpleNamespace(message_id=150),
    )
    context: Any = SimpleNamespace(
        bot=SimpleNamespace(delete_messages=delete_messages),
        bot_data={}, args=[])
    asyncio.run(handlers.clear_cmd(update, context))
    assert sorted(i for b in deleted for i in b) == list(range(1, 151))


def test_help_has_no_any_login_section() -> None:
    assert "any login" not in handlers.HELP
    assert "/clear" in handlers.HELP


def test_slot_menu_button_moves_one_step() -> None:
    from zoneinfo import ZoneInfo
    edits: list[tuple[str, Any]] = []

    async def edit_message_text(text: str, reply_markup: Any = None) -> None:
        edits.append((text, reply_markup))

    query: Any = SimpleNamespace(edit_message_text=edit_message_text)
    context: Any = SimpleNamespace(bot_data={"config": SimpleNamespace(
        timezone=ZoneInfo("Asia/Singapore"))})
    asyncio.run(handlers._slot_menu(query, "os:days", context))
    text, markup = edits[-1]
    assert text.startswith("Open an evaluation slot")
    first = markup.inline_keyboard[0][0]
    assert first.callback_data.startswith("os:d:")
    asyncio.run(handlers._slot_menu(query, "os:d:20000101", context))
    assert edits[-1][0].startswith("That time has passed")


class SlotAccounts:
    """Fake accounts holding intra slot chunks."""

    def __init__(self, chunks: list[dict[str, Any]],
                 refuse_open: bool = False) -> None:
        self.chunks = chunks
        self.refuse_open = refuse_open
        self.opened: list[tuple[str, str]] = []
        self.deleted: list[int] = []

    async def get(self, telegram_id: int) -> Any:
        return SimpleNamespace(login="gab-lee", telegram_id=telegram_id)

    async def slots(self, acc: Any) -> list[dict[str, Any]]:
        return [c for c in self.chunks if c["id"] not in self.deleted]

    async def open_slot(self, acc: Any, begin: str, end: str) -> list[Any]:
        from ftbot.intra import IntraError
        if self.refuse_open:
            raise IntraError("Slot overlaps another slot")
        self.opened.append((begin, end))
        return []

    async def delete_slot(self, acc: Any, slot_id: int) -> None:
        self.deleted.append(slot_id)


def _chunk(sid: int, begin: Any, booked: bool = False) -> dict[str, Any]:
    from datetime import timedelta
    return {"id": sid, "begin_at": begin.isoformat(),
            "end_at": (begin + timedelta(minutes=15)).isoformat(),
            "scale_team": {"id": 1} if booked else None}


def _slot_ctx(accounts: Any) -> tuple[Any, Any, list[tuple[str, Any]]]:
    from zoneinfo import ZoneInfo
    edits: list[tuple[str, Any]] = []

    async def edit_message_text(text: str, reply_markup: Any = None,
                                **_: Any) -> None:
        edits.append((text, reply_markup))

    query: Any = SimpleNamespace(edit_message_text=edit_message_text)
    context: Any = SimpleNamespace(bot_data={
        "accounts": accounts,
        "config": SimpleNamespace(timezone=ZoneInfo("Asia/Singapore"))})
    return query, context, edits


def _future(hours: int) -> Any:
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc).replace(minute=0, second=0,
                                             microsecond=0)
    return now + timedelta(hours=hours)


def test_remove_and_move_lists_skip_booked_slots() -> None:
    from datetime import timedelta
    free, booked = _future(30), _future(50)
    accounts = SlotAccounts([
        _chunk(1, free), _chunk(2, free + timedelta(minutes=15)),
        _chunk(3, booked, booked=True)])
    query, context, edits = _slot_ctx(accounts)
    acc: Any = SimpleNamespace()
    asyncio.run(handlers._slot_action(query, context, acc, "sl:rm"))
    rm = [b.callback_data for row in edits[-1][1].inline_keyboard
          for b in row]
    assert f"sl:rm:{int(free.timestamp())}" in rm
    assert f"sl:rm:{int(booked.timestamp())}" not in rm
    asyncio.run(handlers._slot_action(
        query, context, acc, f"sl:rm:{int(booked.timestamp())}"))
    assert "fully booked" in edits[-1][0]
    asyncio.run(handlers._slot_action(
        query, context, acc, f"sl:mv:{int(free.timestamp())}"))
    assert edits[-1][0].startswith("Moving ")
    first = edits[-1][1].inline_keyboard[0][0].callback_data
    assert first.startswith(f"mv:{int(free.timestamp())}:d:")


def test_move_opens_new_then_closes_old() -> None:
    from datetime import timedelta
    old, new = _future(30), _future(60)
    accounts = SlotAccounts([_chunk(1, old),
                             _chunk(2, old + timedelta(minutes=15))])
    query, context, edits = _slot_ctx(accounts)
    data = f"mvgo:{int(old.timestamp())}:{int(new.timestamp())}:60"
    asyncio.run(handlers._move(query, context, cast(Any, None), data))
    assert len(accounts.opened) == 1
    assert accounts.deleted == [1, 2]
    assert edits[-1][0].startswith("Moved ")


def test_move_keeps_old_slot_when_intra_refuses_new() -> None:
    old, new = _future(30), _future(31)
    accounts = SlotAccounts([_chunk(1, old)], refuse_open=True)
    query, context, edits = _slot_ctx(accounts)
    data = f"mvgo:{int(old.timestamp())}:{int(new.timestamp())}:60"
    asyncio.run(handlers._move(query, context, cast(Any, None), data))
    assert accounts.deleted == []
    assert "old slot stays as it is" in edits[-1][0]
