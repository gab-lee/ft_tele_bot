"""Background check: message people about new and soon evaluations, and
about their open slots shortly before they start.

Runs every POLL_MINUTES while the service is awake. On Render's free plan,
keep it awake with a free pinger (see the README), or checks only happen
while someone is using the bot.
"""

import logging
import time
from datetime import datetime, timezone

from telegram.error import Forbidden, TelegramError
from telegram.ext import ContextTypes

from . import format as fmt
from .accounts import Accounts, NotLinked
from .config import Config
from .intra import IntraError

log = logging.getLogger(__name__)

PRUNE_EVERY = 24 * 3600
KEEP_DAYS = 30


async def check_all(context: ContextTypes.DEFAULT_TYPE) -> None:
    config: Config = context.bot_data["config"]
    accounts: Accounts = context.bot_data["accounts"]
    store = accounts.store
    for acc in await store.all():
        if not acc.notify or acc.broken:
            continue
        try:
            evals = await accounts.upcoming_evals(acc)
        except NotLinked:
            # Turn messages off so we do not repeat this every check.
            acc.notify = False
            await store.save(acc)
            await _tell(context, acc.telegram_id,
                        "Your 42 sign-in ran out. Send /login to sign in "
                        "again, then /notify on.")
            continue
        except IntraError as err:
            log.warning("check for %s failed: %s", acc.telegram_id, err)
            continue
        notes = fmt.plan_notifications(
            evals, acc.login, await store.seen(acc.telegram_id), acc.synced,
            datetime.now(timezone.utc), config.remind_minutes,
            config.timezone,
        )
        try:
            windows = fmt.slot_windows(await accounts.slots(acc))
        except (NotLinked, IntraError) as err:
            log.warning("slot check for %s failed: %s", acc.telegram_id, err)
            windows = []
        notes += fmt.plan_slot_reminders(
            windows, await store.seen(acc.telegram_id),
            datetime.now(timezone.utc), config.remind_minutes,
            config.timezone,
        )
        sent: list[str] = []
        for note in notes:
            if note.text is None:
                sent.append(note.key)
            elif await _tell(context, acc.telegram_id, note.text):
                sent.append(note.key)
                await store.add_sent(acc.telegram_id, note.key, note.text)
        await store.mark_seen(acc.telegram_id, sent)
        if not acc.synced:
            fresh = await store.get(acc.telegram_id)
            if fresh:
                fresh.synced = True
                await store.save(fresh)

    last = float(context.bot_data.get("last_prune", 0.0))
    if time.time() - last > PRUNE_EVERY:
        context.bot_data["last_prune"] = time.time()
        await store.prune_seen(KEEP_DAYS)


async def _tell(context: ContextTypes.DEFAULT_TYPE, chat_id: int,
                text: str) -> bool:
    try:
        await context.bot.send_message(chat_id, text)
        return True
    except Forbidden:
        return True  # they blocked the bot: do not retry forever
    except TelegramError as err:
        log.warning("could not message %s: %s", chat_id, err)
        return False
