# ft-telegram-bot

A private Telegram bot for checking your 42 intra from your phone.

| Command | What it shows |
|---|---|
| `/user [login]` | Name, campus, where they are logged in, level per cursus, eval points, wallet |
| `/logtime [login] [days]` | Hours on campus over the last N days (default 7, max 90) |
| `/projects [login]` | Latest 20 projects with status and marks |
| `/evals [login]` | Upcoming evaluations for that login |

Leave out the login to use your own (`FT_DEFAULT_LOGIN`). Only Telegram ids in
`ALLOWED_USER_IDS` get answers; anyone else is told their id and nothing more.

The bot uses long polling, so the server needs no domain, HTTPS or open port.

## Secrets

All secrets live in a `.env` file on the machine that runs the bot. `.env` is in
`.gitignore`. Never commit it and never paste the values into a chat.

| Variable | Where it comes from |
|---|---|
| `TELEGRAM_BOT_TOKEN` | @BotFather, `/newbot` |
| `FT_CLIENT_ID`, `FT_CLIENT_SECRET` | Your 42 API app (see below) |
| `ALLOWED_USER_IDS` | Your numeric Telegram id, from @userinfobot |
| `FT_DEFAULT_LOGIN` | Your 42 login |

## 1. Create the Telegram bot

1. In Telegram, open @BotFather and send `/newbot`.
2. Pick a display name and a username ending in `bot`.
3. BotFather replies with a token. Keep it for the `.env` file only.
4. Open @userinfobot and note your numeric id for `ALLOWED_USER_IDS`.

## 2. Create the 42 API app

1. Go to https://profile.intra.42.fr/oauth/applications/new
2. Name it (e.g. `telegram-bot`). For the redirect URI, any value works because
   the bot uses the client_credentials flow, e.g. `http://localhost`.
3. Leave the scope as `public` and submit.
4. Copy the UID into `FT_CLIENT_ID` and the SECRET into `FT_CLIENT_SECRET`.
   42 secrets expire after a while; when the bot says it could not get a token,
   generate a new secret on the same page.

## 3. Run it locally (optional)

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env   # then fill it in
.venv/bin/python -m ftbot
```

Send `/start` to your bot.

## 4. Run it on a server (Ubuntu, systemd)

```bash
# on the server, as root
apt update && apt install -y python3-venv git
useradd --system --create-home --home-dir /opt/ft-telegram-bot ftbot
sudo -u ftbot git clone git@github.com:gab-lee/ft-telegram-bot.git /opt/ft-telegram-bot/app
```

The repo is private, so give the server a read-only deploy key first: run
`ssh-keygen -t ed25519` on the server, then add the `.pub` file under the repo's
Settings > Deploy keys (leave "Allow write access" off).

Then:

```bash
cd /opt/ft-telegram-bot/app
sudo -u ftbot python3 -m venv .venv
sudo -u ftbot .venv/bin/pip install -r requirements.txt
sudo -u ftbot cp .env.example .env
sudo -u ftbot nano .env          # paste the secrets here, on the server only
chmod 600 .env
cp deploy/ft-telegram-bot.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now ft-telegram-bot
journalctl -u ft-telegram-bot -f   # watch the logs
```

To update later: `cd /opt/ft-telegram-bot/app && sudo -u ftbot git pull && systemctl restart ft-telegram-bot`.

### Or with Docker

```bash
docker build -t ft-telegram-bot .
docker run -d --restart unless-stopped --env-file .env --name ftbot ft-telegram-bot
```

## Development

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest
.venv/bin/flake8 ftbot tests
.venv/bin/mypy ftbot tests
```

## Notes

- The intra allows about 2 requests a second per app; the client spaces calls out.
- `/evals` reads `/v2/users/{login}/scale_teams` with `filter[future]=true`.
  With an app token the intra may hide the evaluator until the slot starts, or
  return nothing for other people's evaluations. If it stays empty for you, that
  endpoint needs a user token (a later upgrade).
- Logs keep the `httpx` logger at WARNING, because its request lines include the
  bot token in the URL.
