"""Telegram command handlers."""

import html
from collections.abc import Callable, Coroutine
from datetime import datetime, timedelta, timezone
from typing import Any

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from . import format as fmt
from . import holygraph, slotmenu
from .accounts import Accounts, NotLinked
from .config import Config
from .intra import IntraClient, IntraError
from .secrets import Box
from .store import Account

Ctx = ContextTypes.DEFAULT_TYPE

HELP = (
    "/login  sign in with 42 (or switch account)\n"
    "/user  profile, level, eval points, where you are\n"
    "/stats  level, milestone, blackhole deadline\n"
    "/holygraph  Common Core checklist by circle\n"
    "/projects  latest projects and marks\n"
    "/logtime [days]  hours on campus (default 7 days)\n"
    "/evals  your upcoming evaluations\n"
    "/slots  your upcoming slots, with buttons to add, remove or move\n"
    "/openslot  open a slot from a menu (day, time, length)\n"
    "/closeslot 1  close slot number 1 from /slots\n"
    "/notify on|off  messages for bookings and reminders for evaluations "
    "and slots\n"
    "/catchup [days]  messages I sent you (default 7 days, up to 30)\n"
    "/exams  the next 4 exams at your campus\n"
    "/peek  who is logged in at your campus now\n"
    "/clear  delete this chat's messages from the last 48 hours\n"
    "/logout  forget your 42 account\n"
    "\n"
    "Everything except /login, /help, /clear and /logout needs a 42 "
    "sign-in."
)

NOT_LINKED = "Sign in with 42 first: /login"


def _config(context: Ctx) -> Config:
    config: Config = context.bot_data["config"]
    return config


def _intra(context: Ctx) -> IntraClient:
    intra: IntraClient = context.bot_data["intra"]
    return intra


def _accounts(context: Ctx) -> Accounts:
    accounts: Accounts = context.bot_data["accounts"]
    return accounts


def _box(context: Ctx) -> Box:
    box: Box = context.bot_data["box"]
    return box


def _uid(update: Update) -> int | None:
    user = update.effective_user
    return user.id if user else None


def _private(update: Update) -> bool:
    chat = update.effective_chat
    return chat is not None and chat.type == "private"


async def _send(update: Update, text: str,
                markup: InlineKeyboardMarkup | None = None,
                mono: bool = False) -> None:
    """Reply, split into parts if long. mono: show as a code block."""
    if update.effective_message:
        parts = fmt.split_message(text, 3800 if mono else fmt.TELEGRAM_LIMIT)
        for n, part in enumerate(parts):
            last = n == len(parts) - 1
            if mono:
                await update.effective_message.reply_text(
                    f"<pre>{html.escape(part)}</pre>",
                    parse_mode=ParseMode.HTML,
                    reply_markup=markup if last else None,
                )
            else:
                await update.effective_message.reply_text(
                    part, reply_markup=markup if last else None
                )


async def _account(update: Update, context: Ctx) -> Account | None:
    uid = _uid(update)
    if uid is None:
        return None
    try:
        return await _accounts(context).get(uid)
    except NotLinked:
        return None


def login_markup(context: Ctx, telegram_id: int) -> InlineKeyboardMarkup:
    config = _config(context)
    url = _intra(context).authorize_url(
        config.redirect_uri, _box(context).make_state(telegram_id)
    )
    return InlineKeyboardMarkup([[InlineKeyboardButton("Sign in with 42",
                                                       url=url)]])


Handler = Callable[[Update, Ctx], Coroutine[Any, Any, None]]


def _wrap(func: Handler, need_login: bool) -> Handler:
    """Turn sign-in and 42 errors into short replies.

    need_login: refuse until the person has signed in with 42.
    """

    async def wrapper(update: Update, context: Ctx) -> None:
        if _uid(update) is None:
            return
        try:
            if need_login:
                await _accounts(context).get(_uid(update) or 0)
            await func(update, context)
        except NotLinked:
            await _send(update, NOT_LINKED)
        except IntraError as err:
            await _send(update, str(err))

    return wrapper


def guarded(func: Handler) -> Handler:
    """A command for people signed in with 42."""
    return _wrap(func, need_login=True)


def open_cmd(func: Handler) -> Handler:
    """A command that works before sign-in (start, login, help, logout)."""
    return _wrap(func, need_login=False)


# ---- sign-in ---------------------------------------------------------------


@open_cmd
async def start(update: Update, context: Ctx) -> None:
    acc = await _account(update, context)
    if acc:
        await _send(update, f"Signed in as {acc.login}.\n\n" + HELP)
        return
    await login(update, context)


@open_cmd
async def login(update: Update, context: Ctx) -> None:
    uid = _uid(update)
    if uid is None:
        return
    if not _private(update):
        await _send(update, "Message me directly to sign in.")
        return
    await _send(
        update,
        "Tap the button and sign in on the 42 intra. The link works for "
        "15 minutes and only for you.",
        login_markup(context, uid),
    )


@open_cmd
async def logout(update: Update, context: Ctx) -> None:
    uid = _uid(update)
    if uid is not None:
        await _accounts(context).store.delete(uid)
    await _send(update, "Done. I forgot your 42 account and tokens.")


@open_cmd
async def help_cmd(update: Update, context: Ctx) -> None:
    await _send(update, HELP)


@open_cmd
async def clear_cmd(update: Update, context: Ctx) -> None:
    """Delete the chat's recent messages, the user's and the bot's.

    Bots cannot list a chat's history, so this walks message ids back from
    the /clear message. Telegram only lets a bot delete messages that are
    less than 48 hours old; older ones stay.
    """
    message = update.effective_message
    chat = update.effective_chat
    if message is None or chat is None:
        return
    if not _private(update):
        await _send(update, "Message me directly to use /clear.")
        return
    for batch in fmt.clear_batches(message.message_id):
        try:
            await context.bot.delete_messages(chat.id, batch)
        except TelegramError:
            # A batch can fail if nothing in it can be deleted (too old,
            # already gone). Carry on with the rest.
            continue


# ---- the person's own data -------------------------------------------------


@guarded
async def evals_cmd(update: Update, context: Ctx) -> None:
    args = context.args or []
    if args:
        login_arg = args[0].lower()
        if not fmt.valid_login(login_arg):
            await _send(update, "Give a valid 42 login.")
            return
        evals = await _intra(context).upcoming_evals(login_arg)
        await _send(update, fmt.format_evals(login_arg, evals), mono=True)
        return
    acc = await _accounts(context).get(_uid(update) or 0)
    evals = await _accounts(context).upcoming_evals(acc)
    await _send(update, fmt.format_my_evals(acc.login, evals,
                                            _config(context).timezone),
                mono=True)


@guarded
async def notify_cmd(update: Update, context: Ctx) -> None:
    acc = await _accounts(context).get(_uid(update) or 0)
    args = [a.lower() for a in context.args or []]
    if args and args[0] in ("on", "off"):
        acc.notify = args[0] == "on"
        await _accounts(context).store.save(acc)
    state = "on" if acc.notify else "off"
    await _send(update, f"Evaluation messages are {state}. "
                "Use /notify on or /notify off to change.")


@guarded
async def catchup_cmd(update: Update, context: Ctx) -> None:
    acc = await _accounts(context).get(_uid(update) or 0)
    days = 7
    args = context.args or []
    if args and args[0].isdigit():
        days = max(1, min(int(args[0]), 30))
    since = datetime.now(timezone.utc) - timedelta(days=days)
    history = await _accounts(context).store.sent_since(
        acc.telegram_id, since.timestamp()
    )
    await _send(update, fmt.format_catchup(history, days,
                                           _config(context).timezone),
                mono=True)


MAX_PICK = 10  # slots offered as buttons for remove and move


async def _future_windows(context: Ctx, acc: Account) -> list[fmt.Window]:
    now = datetime.now(timezone.utc)
    windows = fmt.slot_windows(await _accounts(context).slots(acc))
    return [w for w in windows if w.end > now]


def _slots_markup(windows: list[fmt.Window]) -> InlineKeyboardMarkup:
    row = [InlineKeyboardButton("Add slot", callback_data="os:days")]
    if any(w.free_ids for w in windows):
        row.append(InlineKeyboardButton("Remove slot", callback_data="sl:rm"))
    if any(w.free_ids and not w.booked for w in windows):
        row.append(InlineKeyboardButton("Move slot", callback_data="sl:mv"))
    return InlineKeyboardMarkup([row])


@guarded
async def slots_cmd(update: Update, context: Ctx) -> None:
    acc = await _accounts(context).get(_uid(update) or 0)
    windows = await _future_windows(context, acc)
    await _send(update, fmt.format_windows(windows, _config(context).timezone),
                _slots_markup(windows), mono=True)


async def _slots_view(query: Any, context: Ctx, acc: Account,
                      action: str) -> None:
    """The /slots list and its menu: sl:menu, sl:rm (pick) and sl:mv (pick)."""
    tz = _config(context).timezone
    windows = await _future_windows(context, acc)
    if action == "menu":
        await query.edit_message_text(
            f"<pre>{html.escape(fmt.format_windows(windows, tz))}</pre>",
            parse_mode=ParseMode.HTML, reply_markup=_slots_markup(windows))
        return
    if action == "rm":
        pick = [w for w in windows if w.free_ids][:MAX_PICK]
        title = "Which slot should I remove? Booked slots are not listed."
        data = "sl:rm:{}"
    else:
        pick = [w for w in windows if w.free_ids and not w.booked][:MAX_PICK]
        title = ("Which slot should I move? Slots with a booking are not "
                 "listed, since a booked evaluation cannot move.")
        data = "sl:mv:{}"
    rows = [[InlineKeyboardButton(
        slotmenu.window_label(w.begin, w.end, tz),
        callback_data=data.format(int(w.begin.timestamp())))] for w in pick]
    rows.append([InlineKeyboardButton("Back", callback_data="sl:menu"),
                 InlineKeyboardButton("Cancel", callback_data="cancel")])
    if not pick:
        title = "There is no slot I can change."
    await query.edit_message_text(title,
                                  reply_markup=InlineKeyboardMarkup(rows))


async def _slot_action(query: Any, context: Ctx, acc: Account,
                       data: str) -> None:
    """sl:menu, sl:rm, sl:mv, then sl:rm:<start> or sl:mv:<start>."""
    parts = data.split(":")
    if len(parts) == 2:
        await _slots_view(query, context, acc, parts[1])
        return
    tz = _config(context).timezone
    start_ts = int(parts[2])
    windows = await _future_windows(context, acc)
    match = [w for w in windows if int(w.begin.timestamp()) == start_ts]
    if not match or not match[0].free_ids:
        await query.edit_message_text(
            "That slot is gone or fully booked now. Send /slots to look "
            "again.")
        return
    window = match[0]
    label = slotmenu.window_label(window.begin, window.end, tz)
    if parts[1] == "rm":
        booked = " The booked part stays." if window.booked else ""
        await query.edit_message_text(
            f"Remove your slot {label}?{booked}",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("Remove slot",
                                      callback_data=f"close:{start_ts}")],
                [InlineKeyboardButton("Back", callback_data="sl:rm"),
                 InlineKeyboardButton("Cancel", callback_data="cancel")],
            ]))
        return
    if window.booked:
        await query.edit_message_text(
            "Someone booked part of that slot, so it cannot move. Send "
            "/slots to look again.")
        return
    step = slotmenu.day_step(datetime.now(tz), f"mv:{start_ts}", "sl:mv")
    await query.edit_message_text(f"Moving {label}.\n{step.text}",
                                  reply_markup=_markup(step))


async def _move(query: Any, context: Ctx, acc: Account, data: str) -> None:
    """mvgo:<old start>:<new start>:<minutes>: open the new slot, then
    close the old one only if that worked and nobody booked it meanwhile."""
    tz = _config(context).timezone
    _, old, new, minutes = data.split(":")
    begin = datetime.fromtimestamp(int(new), timezone.utc)
    end = begin + timedelta(minutes=int(minutes))
    new_label = slotmenu.window_label(begin, end, tz)
    try:
        await _accounts(context).open_slot(acc, begin.isoformat(),
                                           end.isoformat())
    except IntraError as err:
        await query.edit_message_text(
            f"The intra refused the new slot, so your old slot stays as it "
            f"is. {err}")
        return
    windows = await _future_windows(context, acc)
    match = [w for w in windows if int(w.begin.timestamp()) == int(old)]
    if not match:
        await query.edit_message_text(
            f"Opened {new_label}. The old slot was already gone. Check it "
            "with /slots.")
        return
    window = match[0]
    old_label = slotmenu.window_label(window.begin, window.end, tz)
    closed = 0
    try:
        for sid in window.free_ids:
            await _accounts(context).delete_slot(acc, sid)
            closed += 1
    except IntraError as err:
        await query.edit_message_text(
            f"Opened {new_label}, but the intra refused to close all of "
            f"{old_label} ({closed} of {len(window.free_ids)} parts "
            f"closed): {err}. Check it with /slots.")
        return
    kept = (" Someone booked part of the old slot meanwhile, so that part "
            "stays." if window.booked else "")
    await query.edit_message_text(
        f"Moved {old_label} to {new_label}.{kept} Check it with /slots.")


def _confirm(yes_label: str, yes_data: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton(yes_label, callback_data=yes_data),
        InlineKeyboardButton("Cancel", callback_data="cancel"),
    ]])


def _markup(step: slotmenu.Step) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(label, callback_data=data)
         for label, data in row]
        for row in step.rows
    ])


@guarded
async def openslot_cmd(update: Update, context: Ctx) -> None:
    await _accounts(context).get(_uid(update) or 0)
    tz = _config(context).timezone
    args = context.args or []
    if not args:
        step = slotmenu.day_step(datetime.now(tz))
        await _send(update, step.text, _markup(step))
        return
    usage = ("Send /openslot alone for the menu, or type it out:\n"
             "/openslot 2026-12-20 14:00 60 (date, start time, minutes)")
    if len(args) < 2:
        await _send(update, usage)
        return
    try:
        begin = datetime.strptime(f"{args[0]} {args[1]}", "%Y-%m-%d %H:%M")
        minutes = int(args[2]) if len(args) > 2 else 60
    except ValueError:
        await _send(update, usage)
        return
    if minutes % 15 or not 60 <= minutes <= 480:
        await _send(update, "Minutes must be a multiple of 15, from 60 to "
                    "480.")
        return
    begin = begin.replace(tzinfo=tz)
    if begin.minute % 15:
        await _send(update, "Start on a quarter hour, like 14:00 or 14:15.")
        return
    if begin < slotmenu.earliest_start(datetime.now(tz)):
        await _send(update, "Start at least 30 minutes from now.")
        return
    end = begin + timedelta(minutes=minutes)
    await _send(
        update,
        f"Open an evaluation slot on {begin:%a %d %b %H:%M} to {end:%H:%M} "
        f"({tz.key})? Other students can then book you to evaluate them.",
        _confirm("Open slot", f"open:{int(begin.timestamp())}:{minutes}"),
    )


async def _slot_menu(query: Any, data: str, context: Ctx) -> None:
    """Move the day/time/length menu one step, editing the same message.

    data is os:<step>... for a new slot, mv:<old start>:<step>... for a move.
    """
    tz = _config(context).timezone
    now = datetime.now(tz)
    step: slotmenu.Step | None = None
    old_label: str | None = None
    try:
        if data.startswith("mv:"):
            _, old, tail = data.split(":", 2)
            prefix = f"mv:{int(old)}"
            was = datetime.fromtimestamp(int(old), tz)
            old_label = f"from {was:%a %d %b %H:%M}"
            back = "sl:mv"
        else:
            prefix, tail, back = "os", data[3:], "sl:menu"
        parts = tail.split(":")
        if parts[0] == "days":
            step = slotmenu.day_step(now, prefix, back)
        elif parts[0] == "d":
            step = slotmenu.hour_step(now, parts[1], prefix)
        elif parts[0] == "h":
            step = slotmenu.minute_step(now, parts[1], parts[2], prefix)
        elif parts[0] == "m":
            step = slotmenu.length_step(now, parts[1], parts[2], tz, prefix)
        elif parts[0] == "c":
            step = slotmenu.confirm_step(now, int(parts[1]), int(parts[2]),
                                         tz, prefix, old_label)
    except (IndexError, ValueError):
        step = None
    if step is None:
        await query.edit_message_text(
            "That time has passed. Send /slots to pick again.")
        return
    await query.edit_message_text(step.text, reply_markup=_markup(step))


@guarded
async def closeslot_cmd(update: Update, context: Ctx) -> None:
    acc = await _accounts(context).get(_uid(update) or 0)
    args = context.args or []
    if not args or not args[0].isdigit():
        await _send(update, "Usage: /closeslot 1 (a number from /slots)")
        return
    windows = fmt.slot_windows(await _accounts(context).slots(acc))
    index = int(args[0]) - 1
    if not 0 <= index < len(windows):
        await _send(update, "No slot with that number. See /slots.")
        return
    window = windows[index]
    if not window.free_ids:
        await _send(update, "All of that slot is booked. Booked evaluations "
                    "are cancelled on the intra, not here.")
        return
    tz = _config(context).timezone
    booked = (" The booked part stays." if window.booked else "")
    await _send(
        update,
        f"Close your slot {window.begin.astimezone(tz):%a %d %b %H:%M} to "
        f"{window.end.astimezone(tz):%H:%M}?{booked}",
        _confirm("Close slot", f"close:{int(window.begin.timestamp())}"),
    )


@guarded
async def button(update: Update, context: Ctx) -> None:
    query = update.callback_query
    if query is None or not query.data:
        return
    await query.answer()
    if query.data == "cancel":
        await query.edit_message_text("Cancelled. Nothing changed.")
        return
    if query.data.startswith(("os:", "mv:")):
        await _slot_menu(query, query.data, context)
        return
    acc = await _accounts(context).get(query.from_user.id)
    if query.data.startswith("sl:"):
        await _slot_action(query, context, acc, query.data)
        return
    if query.data.startswith("mvgo:"):
        await _move(query, context, acc, query.data)
        return
    tz = _config(context).timezone
    kind, _, rest = query.data.partition(":")
    if kind == "open":
        start_ts, minutes = (int(x) for x in rest.split(":"))
        begin = datetime.fromtimestamp(start_ts, timezone.utc)
        end = begin + timedelta(minutes=minutes)
        try:
            await _accounts(context).open_slot(
                acc, begin.isoformat(), end.isoformat()
            )
        except IntraError as err:
            await query.edit_message_text(f"The slot was not opened. {err}")
            return
        await query.edit_message_text(
            f"Opened {begin.astimezone(tz):%a %d %b %H:%M} to "
            f"{end.astimezone(tz):%H:%M}. Check it with /slots."
        )
    elif kind == "close":
        start_ts = int(rest)
        windows = fmt.slot_windows(await _accounts(context).slots(acc))
        match = [w for w in windows if int(w.begin.timestamp()) == start_ts]
        if not match:
            await query.edit_message_text("That slot is gone already.")
            return
        closed = 0
        try:
            for sid in match[0].free_ids:
                await _accounts(context).delete_slot(acc, sid)
                closed += 1
        except IntraError as err:
            await query.edit_message_text(
                f"Closed {closed} of {len(match[0].free_ids)} parts, then the "
                f"intra refused: {err}"
            )
            return
        await query.edit_message_text("Removed. Check it with /slots.")


# ---- public look-ups (the app's own token) ---------------------------------


async def _login_for(update: Update, context: Ctx) -> str | None:
    args = context.args or []
    if args and not args[0].isdigit():
        return args[0].lower()
    acc = await _accounts(context).get(_uid(update) or 0)
    return acc.login


@guarded
async def user_cmd(update: Update, context: Ctx) -> None:
    login_arg = await _login_for(update, context)
    if not login_arg or not fmt.valid_login(login_arg):
        await _send(update, "Give a valid 42 login, e.g. /user gab-lee")
        return
    user = await _intra(context).user(login_arg)
    await _send(update, fmt.format_user(user), mono=True)


@guarded
async def logtime_cmd(update: Update, context: Ctx) -> None:
    login_arg = await _login_for(update, context)
    if not login_arg or not fmt.valid_login(login_arg):
        await _send(update, "Give a valid 42 login, e.g. /logtime gab-lee 7")
        return
    days = 7
    for arg in context.args or []:
        if arg.isdigit():
            days = max(1, min(int(arg), 90))
    end = datetime.now(timezone.utc) + timedelta(days=1)
    begin = end - timedelta(days=days)
    stats = await _intra(context).locations_stats(
        login_arg, begin.date().isoformat(), end.date().isoformat()
    )
    await _send(update, fmt.format_logtime(login_arg, stats, days), mono=True)


@guarded
async def projects_cmd(update: Update, context: Ctx) -> None:
    login_arg = await _login_for(update, context)
    if not login_arg or not fmt.valid_login(login_arg):
        await _send(update, "Give a valid 42 login, e.g. /projects gab-lee")
        return
    projects = await _intra(context).projects(login_arg)
    await _send(update, fmt.format_projects(login_arg, projects), mono=True)


@guarded
async def stats_cmd(update: Update, context: Ctx) -> None:
    login_arg = await _login_for(update, context)
    if not login_arg or not fmt.valid_login(login_arg):
        await _send(update, "Give a valid 42 login, e.g. /stats gab-lee")
        return
    intra = _intra(context)
    user = await intra.user(login_arg)
    quests = await intra.quests(int(user["id"]))
    await _send(update, fmt.format_stats(user, quests,
                                         datetime.now(timezone.utc),
                                         _config(context).timezone),
                mono=True)


@guarded
async def holygraph_cmd(update: Update, context: Ctx) -> None:
    login_arg = await _login_for(update, context)
    if not login_arg or not fmt.valid_login(login_arg):
        await _send(update, "Give a valid 42 login, e.g. /holygraph gab-lee")
        return
    intra = _intra(context)
    user = await intra.user(login_arg)
    quests = await intra.quests(int(user["id"]))
    await _send(update, holygraph.format_holygraph(user, quests), mono=True)


async def _campus(update: Update, context: Ctx) -> tuple[int, str] | None:
    """The primary campus of the signed-in person."""
    acc = await _accounts(context).get(_uid(update) or 0)
    login_arg = acc.login
    campus = fmt.primary_campus(await _intra(context).user(login_arg))
    if campus is None:
        await _send(update, f"No campus found for {login_arg}.")
    return campus


@guarded
async def exams_cmd(update: Update, context: Ctx) -> None:
    campus = await _campus(update, context)
    if campus is None:
        return
    acc = await _accounts(context).get(_uid(update) or 0)
    exams = await _accounts(context).campus_exams(acc, campus[0])
    await _send(update, fmt.format_exams(campus[1], exams,
                                         _config(context).timezone),
                mono=True)


@guarded
async def peek_cmd(update: Update, context: Ctx) -> None:
    campus = await _campus(update, context)
    if campus is None:
        return
    locations = await _intra(context).campus_locations(campus[0])
    await _send(update, fmt.format_peek(campus[1], locations), mono=True)
