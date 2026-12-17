"""Telegram command handlers."""

from datetime import datetime, timedelta, timezone

from telegram import Update
from telegram.ext import ContextTypes

from . import format as fmt
from .config import Config
from .intra import IntraClient, IntraError

HELP = (
    "Commands:\n"
    "/user [login]  profile, level, eval points, where they are\n"
    "/logtime [login] [days]  hours on campus (default 7 days)\n"
    "/projects [login]  latest projects and marks\n"
    "/evals [login]  upcoming evaluations\n"
    "Without a login, your own (FT_DEFAULT_LOGIN) is used."
)


def _config(context: ContextTypes.DEFAULT_TYPE) -> Config:
    config: Config = context.bot_data["config"]
    return config


def _intra(context: ContextTypes.DEFAULT_TYPE) -> IntraClient:
    intra: IntraClient = context.bot_data["intra"]
    return intra


def _allowed(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    user = update.effective_user
    return user is not None and user.id in _config(context).allowed_user_ids


def _login_arg(context: ContextTypes.DEFAULT_TYPE) -> str | None:
    args = context.args or []
    login = args[0].lower() if args and not args[0].isdigit() else None
    return login or _config(context).default_login


async def _send(update: Update, text: str) -> None:
    if update.effective_message:
        await update.effective_message.reply_text(text)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not _allowed(update, context):
        uid = user.id if user else "?"
        await _send(update, f"Not authorised. Your Telegram id is {uid}.")
        return
    await _send(update, "Hi! " + HELP)


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if _allowed(update, context):
        await _send(update, HELP)


async def _run(update: Update, context: ContextTypes.DEFAULT_TYPE,
               kind: str) -> None:
    if not _allowed(update, context):
        return
    login = _login_arg(context)
    if not login or not fmt.valid_login(login):
        await _send(update, "Give a valid 42 login, e.g. /user gab-lee")
        return
    intra = _intra(context)
    try:
        if kind == "user":
            text = fmt.format_user(await intra.user(login))
        elif kind == "logtime":
            days = 7
            for arg in context.args or []:
                if arg.isdigit():
                    days = max(1, min(int(arg), 90))
            end = datetime.now(timezone.utc) + timedelta(days=1)
            begin = end - timedelta(days=days)
            stats = await intra.locations_stats(
                login, begin.date().isoformat(), end.date().isoformat()
            )
            text = fmt.format_logtime(login, stats, days)
        elif kind == "projects":
            text = fmt.format_projects(login, await intra.projects(login))
        else:
            text = fmt.format_evals(login, await intra.upcoming_evals(login))
    except IntraError as err:
        text = str(err)
    await _send(update, text)


async def user_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _run(update, context, "user")


async def logtime_cmd(update: Update,
                      context: ContextTypes.DEFAULT_TYPE) -> None:
    await _run(update, context, "logtime")


async def projects_cmd(update: Update,
                       context: ContextTypes.DEFAULT_TYPE) -> None:
    await _run(update, context, "projects")


async def evals_cmd(update: Update,
                    context: ContextTypes.DEFAULT_TYPE) -> None:
    await _run(update, context, "evals")
