"""The small web server: Telegram's webhook, the 42 sign-in return page,
and a health check that a pinger can call to keep a free host awake."""

import hmac
import html
import logging

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, PlainTextResponse, Response
from starlette.routing import Route
from telegram import Update
from telegram.ext import Application

from .accounts import Accounts
from .config import Config
from .intra import IntraClient, IntraError
from .secrets import Box

log = logging.getLogger(__name__)

WEBHOOK_PATH = "/telegram"


def _page(title: str, body: str, status: int = 200) -> HTMLResponse:
    doc = (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width'>"
        f"<title>{html.escape(title)}</title></head>"
        "<body style='font-family:sans-serif;max-width:32em;margin:3em auto'>"
        f"<h1>{html.escape(title)}</h1><p>{html.escape(body)}</p>"
        "</body></html>"
    )
    return HTMLResponse(doc, status_code=status)


def build_web(app: Application,  # type: ignore[type-arg]
              config: Config, intra: IntraClient, accounts: Accounts,
              box: Box) -> Starlette:

    async def telegram(request: Request) -> Response:
        got = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if not hmac.compare_digest(got, config.webhook_secret):
            return Response(status_code=403)
        data = await request.json()
        await app.update_queue.put(Update.de_json(data, app.bot))
        return Response()

    async def oauth_callback(request: Request) -> Response:
        if request.query_params.get("error"):
            return _page("Not signed in",
                         "The 42 sign-in was cancelled. You can close this page.",
                         400)
        telegram_id = box.read_state(request.query_params.get("state", ""))
        code = request.query_params.get("code", "")
        if telegram_id is None or not code:
            return _page("Link expired",
                         "This sign-in link is old or not valid. Send /login "
                         "to the bot for a new one.", 400)
        allowed = config.allowed_user_ids
        if allowed and telegram_id not in allowed:
            return _page("Not allowed", "This bot is private.", 403)
        try:
            tokens = await intra.exchange_code(code, config.redirect_uri)
            acc = await accounts.link(telegram_id, tokens)
        except IntraError as err:
            log.warning("sign-in failed: %s", err)
            return _page("Sign-in failed",
                         "42 did not accept the sign-in. Send /login to the "
                         "bot and try again.", 400)
        await app.bot.send_message(
            telegram_id,
            f"Signed in as {acc.login}. Try /evals, or /help for everything.",
        )
        return _page("Signed in",
                     f"Signed in as {acc.login}. You can go back to Telegram.")

    async def health(request: Request) -> Response:
        return PlainTextResponse("ok")

    routes = [
        Route("/oauth/callback", oauth_callback, methods=["GET"]),
        Route("/health", health, methods=["GET", "HEAD"]),
        Route("/", health, methods=["GET", "HEAD"]),
    ]
    if config.webhook:
        routes.append(Route(WEBHOOK_PATH, telegram, methods=["POST"]))
    return Starlette(routes=routes)
