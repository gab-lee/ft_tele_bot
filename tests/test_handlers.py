import asyncio
from types import SimpleNamespace
from typing import Any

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
