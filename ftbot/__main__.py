"""Entry point: python -m ftbot"""

import logging
import sys

from telegram import BotCommand
from telegram.ext import Application, CommandHandler

from . import handlers
from .config import ConfigError, load_config
from .intra import IntraClient

WEBHOOK_PATH = "telegram"

COMMANDS = [
    ("user", "Profile, level, eval points"),
    ("logtime", "Hours on campus"),
    ("projects", "Latest projects and marks"),
    ("evals", "Upcoming evaluations"),
    ("help", "List commands"),
]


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

    intra = IntraClient(config.ft_client_id, config.ft_client_secret)

    async def post_init(app: Application) -> None:  # type: ignore[type-arg]
        await app.bot.set_my_commands(
            [BotCommand(name, desc) for name, desc in COMMANDS]
        )

    async def post_shutdown(app: Application) -> None:  # type: ignore[type-arg]
        await intra.close()

    app = (
        Application.builder()
        .token(config.telegram_token)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )
    app.bot_data["config"] = config
    app.bot_data["intra"] = intra
    app.add_handler(CommandHandler("start", handlers.start))
    app.add_handler(CommandHandler("help", handlers.help_cmd))
    app.add_handler(CommandHandler("user", handlers.user_cmd))
    app.add_handler(CommandHandler("logtime", handlers.logtime_cmd))
    app.add_handler(CommandHandler("projects", handlers.projects_cmd))
    app.add_handler(CommandHandler("evals", handlers.evals_cmd))
    if config.webhook_base_url:
        # Webhook: Telegram calls us, which also wakes a sleeping free host.
        app.run_webhook(
            listen="0.0.0.0",
            port=config.port,
            url_path=WEBHOOK_PATH,
            webhook_url=f"{config.webhook_base_url}/{WEBHOOK_PATH}",
            secret_token=config.webhook_secret,
        )
    else:
        # Long polling: no domain, HTTPS or open port needed.
        app.run_polling()


if __name__ == "__main__":
    main()
