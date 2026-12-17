"""Entry point: python -m ftbot"""

import asyncio
import logging
import sys

import uvicorn
from telegram import BotCommand, Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler

from . import handlers
from .accounts import Accounts
from .config import Config, ConfigError, load_config
from .intra import IntraClient
from .notify import check_all
from .secrets import Box
from .store import Store
from .web import WEBHOOK_PATH, build_web

log = logging.getLogger("ftbot")

COMMANDS = [
    ("login", "Sign in with 42"),
    ("evals", "Your upcoming evaluations"),
    ("slots", "Your open evaluation slots"),
    ("openslot", "Open an evaluation slot"),
    ("closeslot", "Close an evaluation slot"),
    ("notify", "Evaluation messages on or off"),
    ("catchup", "Evaluation messages you were sent"),
    ("user", "Profile, level, eval points"),
    ("logtime", "Hours on campus"),
    ("projects", "Latest projects and marks"),
    ("stats", "Level, milestone, blackhole deadline"),
    ("holygraph", "Common Core checklist by circle"),
    ("exams", "The next 4 exams at your campus"),
    ("peek", "Who is logged in at your campus"),
    ("clear", "Delete this chat's last 48 hours"),
    ("logout", "Forget your 42 account"),
    ("help", "List commands"),
]


def build_app(config: Config, accounts: Accounts,
              box: Box) -> Application:  # type: ignore[type-arg]
    app = Application.builder().token(config.telegram_token).build()
    app.bot_data.update(config=config, intra=accounts.intra,
                        accounts=accounts, box=box)
    for name, func in [
        ("start", handlers.start), ("login", handlers.login),
        ("logout", handlers.logout), ("help", handlers.help_cmd),
        ("evals", handlers.evals_cmd), ("notify", handlers.notify_cmd),
        ("catchup", handlers.catchup_cmd),
        ("slots", handlers.slots_cmd), ("openslot", handlers.openslot_cmd),
        ("closeslot", handlers.closeslot_cmd), ("user", handlers.user_cmd),
        ("me", handlers.user_cmd), ("logtime", handlers.logtime_cmd),
        ("projects", handlers.projects_cmd),
        ("stats", handlers.stats_cmd), ("holygraph", handlers.holygraph_cmd),
        ("exams", handlers.exams_cmd), ("exam_schedule", handlers.exams_cmd),
        ("peek", handlers.peek_cmd), ("clear", handlers.clear_cmd),
    ]:
        app.add_handler(CommandHandler(name, func))
    app.add_handler(CallbackQueryHandler(handlers.button))
    return app


async def run(config: Config) -> None:
    box = Box(config.secret_key)
    intra = IntraClient(config.ft_client_id, config.ft_client_secret)
    store = Store(box, config.database_url)
    await store.init()
    if not store.persistent:
        log.warning("DATABASE_URL is not set: sign-ins are kept in a local "
                    "file and are lost when the host restarts.")
    accounts = Accounts(store, intra)
    app = build_app(config, accounts, box)
    web = build_web(app, config, intra, accounts, box)
    server = uvicorn.Server(uvicorn.Config(
        web, host="0.0.0.0", port=config.port, log_level="warning",
    ))
    async with app:
        await app.bot.set_my_commands(
            [BotCommand(name, desc) for name, desc in COMMANDS]
        )
        if app.job_queue is not None:
            app.job_queue.run_repeating(
                check_all, interval=config.poll_minutes * 60, first=20
            )
        await app.start()
        if config.webhook:
            # Telegram calls us, which also wakes a sleeping free host.
            await app.bot.set_webhook(
                url=f"{config.public_url}{WEBHOOK_PATH}",
                secret_token=config.webhook_secret,
                allowed_updates=Update.ALL_TYPES,
            )
        elif app.updater is not None:
            # Long polling: no public address needed for Telegram.
            await app.bot.delete_webhook()
            await app.updater.start_polling()
        log.info("Bot running; sign-in returns to %s", config.redirect_uri)
        try:
            await server.serve()
        finally:
            if app.updater is not None and app.updater.running:
                await app.updater.stop()
            await app.stop()
            await intra.close()


def main() -> None:
    logging.basicConfig(
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        level=logging.INFO,
    )
    # httpx logs full URLs, which include the bot token: keep it quiet.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        config = load_config()
    except ConfigError as err:
        print(err, file=sys.stderr)
        sys.exit(1)
    asyncio.run(run(config))


if __name__ == "__main__":
    main()
