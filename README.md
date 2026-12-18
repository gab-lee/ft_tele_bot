# ft_tele_bot

A Telegram bot for the 42 intra. Each person signs in with their own 42
account, then gets their evaluations, evaluation messages and slot controls in
Telegram.

| Command | What it does |
|---|---|
| `/start`, `/login` | Sends a "Sign in with 42" button. After sign-in the bot knows your login. |
| `/evals` | Your upcoming evaluations, as evaluator and as evaluated |
| `/notify on` / `off` | Messages when an evaluation is booked (including someone booking your slot), a reminder before each evaluation, and a reminder before each open slot starts (on by default) |
| `/catchup [days]` | The evaluation messages the bot sent you, oldest first (default 7 days, up to 30) |
| `/slots` | Your upcoming slots, with Add slot, Remove slot and Move slot buttons (see below) |
| `/openslot` | Opens an evaluation slot from a button menu: day, start time, length, then a confirm button (see below). `/openslot 2026-12-20 14:00 60` still works typed. |
| `/closeslot 1` | Closes slot number 1 from `/slots`, after a confirm button. Booked parts stay. |
| `/user` | Name, campus, where they are logged in, level, eval points, wallet |
| `/logtime [days]` | Hours on campus over the last N days (default 7, max 90) |
| `/projects` | Latest 20 projects with status and marks |
| `/stats` | Common Core level, grade, milestone (highest rank validated), blackhole deadline with days left, eval points, wallet |
| `/holygraph` | Common Core checklist by circle, in a code block (see below) |
| `/exams` (or `/exam_schedule`) | The next 4 exams at your campus, with sign-up counts |
| `/peek` | Everyone logged in at your campus right now, by seat |
| `/clear` | Deletes this chat's messages from the last 48 hours, yours and the bot's (see below) |
| `/help` | Lists the commands |
| `/logout` | Deletes your stored 42 tokens |

Only `/start`, `/login`, `/help`, `/clear` and `/logout` work before you sign
in with 42. Every other command replies "Sign in with 42 first" until you do.
Anyone who signs in can use the bot; there is no list of allowed Telegram
ids. Commands show your own 42 data.

### /clear

Telegram does not let a bot read a chat's history, so `/clear` deletes by
message id, going back from the `/clear` message over the last 2000 ids, 100
at a time. In a private chat a bot may delete both its own messages and
yours, but only ones sent less than 48 hours ago. Older messages stay; use
Telegram's own "Clear history" for those. `/clear` does not sign you out and
does not empty the `/catchup` history.

### Opening a slot from the menu

`/openslot` with nothing after it shows buttons, edited in place at each step:
pick the day (today and the next 13 days), the start hour, the quarter hour,
then the length (1h, 1h30, 2h, 3h or 4h). The last step shows the slot and an
"Open slot" button; nothing is created on the intra until you press it. Every
step has Back and Cancel.

The [42 API docs](https://api.intra.42.fr/apidoc) need a 42 sign-in to read,
so the slot rules there were not checked when this was built. The menu
follows the intra's own slot form: start at least 30 minutes from
now, on a quarter hour, at least 1 hour long, up to 2 weeks ahead. If the
intra refuses a slot anyway, the bot shows the intra's reason.

### Managing slots from /slots

`/slots` lists your upcoming slots and shows three buttons:

- **Add slot**: the same day, time and length menu as `/openslot`.
- **Remove slot**: pick a slot, then confirm. Booked slots are not offered. If
  part of a slot is booked, only the free part is removed.
- **Move slot**: pick a slot, then a new day, time and length, then confirm.
  The [42 API docs](https://api.intra.42.fr/apidoc) list `PATCH /v2/slots/:id`,
  but not which fields it accepts, and a slot on the intra is several
  15-minute pieces, each with its own id. So the bot does not change a slot in
  place. It opens the new slot first and closes the old one only if the new one opened. If the intra
  refuses the new slot (for example because it overlaps the old one), the
  old slot stays as it is. Slots with any booking cannot be moved.

Every step has Back and Cancel, and nothing changes on the intra until you
press the last button.

### Slot reminders

With `/notify on`, the bot checks your slots (`GET /v2/me/slots`) every
`POLL_MINUTES` and messages you `REMIND_MINUTES` (default 30) before each
open slot starts, saying whether anyone booked it. When someone books one of
your slots, the intra creates an evaluation, so you get the "New evaluation
booked" message, then the usual evaluation reminder.

## What the bot cannot do

- **Book an evaluation for you** (pick someone's slot to be evaluated). No
  public 42 API endpoint for that was found, so the bot leaves booking to the
  intra. It can open and close your own evaluator slots instead.
- Other people's upcoming evaluations stay hidden by the intra.

Replies with data come in a code block, printf style: a `===Title` line,
then aligned fields. For example `/stats`:

```
===Stats gab-lee
Level        3.42
Grade        Learner
Started      01 Sep 2026 (15 weeks)
Milestone    rank 01 validated
Blackhole    10 Jan 2027 (24 days left)
Eval points  4
Wallet       10 ₳
```

## What the look-up commands read from the 42 API

These use the bot's own app token, except `/exams`, which uses your own 42
token because the 42 API docs mark that endpoint as needing a user token.

| Command | 42 API call | Cached for |
|---|---|---|
| `/stats` | `GET /v2/users/:login` (`cursus_users` for cursus 21) and `GET /v2/users/:id/quests_users` (`common-core-rank-NN` quests) | 2 min, quests 10 min |
| `/holygraph` | The same two calls: `projects_users` for the checklist, quests for the circle ticks | 2 min, quests 10 min |
| `/exams` | `GET /v2/campus/:id/exams?filter[future]=true` | not cached |
| `/peek` | `GET /v2/campus/:id/locations?filter[active]=true`, up to 600 people | 1 min |

The campus is the signed-in person's primary campus on the intra.

Limits:

- **Pace is not in the public API.** The intra's pace page (milestone
  deadlines on your chosen pace) is not exposed. `/stats` shows the API's
  `blackholed_at` date instead. On the newer milestone system that date may
  not match the deadline the intra shows, so check the intra if they differ.
- **The holy graph circles are kept by hand** in `ftbot/holygraph.py`,
  because the API does not say which circle a project is in. There are two
  lists: 42next (the Common Core with Python modules, read from a public copy
  of the intra holy graph, with Python Modules 07 and 08 left out of
  circle 2) and the classic Common Core. The bot picks 42next
  when you have validated the `42next` quest or have any Python module.
  A circle is ticked when the intra has validated its `common-core-rank-NN`
  quest, or when every project listed for it is validated. Projects that are
  not in the lists show under "Other Common Core projects". Campuses can
  differ, so edit the lists if yours does.

Example `/holygraph`:

```
===Holygraph gab-lee (42next)
[x] Circle 0
  - [x] Libft 125
[x] Circle 1
  - [x] ft_printf 100
  - [x] get_next_line 110
  - [x] push_swap 84
[ ] Circle 2
  - [ ] Born2beroot
  - [x] Python Module 00 100
  - [~] Python Module 03
  - [ ] Python Module 05 / Python Module 05 bis
...
[x] done  [~] in progress  [!] failed  [ ] not started
```

## How it fits together

```
Telegram ──webhook──▶ Render (free web service) ──▶ 42 API
                         │  ▲
         Supabase ◀──────┘  └── cron-job.org pings /health every 5 min
     (accounts, encrypted tokens)
```

- **Sign-in:** the 42 "authorization code" flow. The button opens the intra;
  after you approve, 42 sends you back to `https://<service>/oauth/callback`
  and the bot stores your tokens. The login comes from 42 itself, so nobody can
  claim someone else's login by typing it.
- **Encryption:** each person's 42 tokens are encrypted (Fernet) before they
  go into the database. The key comes from `SECRET_KEY`, which only lives in
  Render. If `SECRET_KEY` changes, people just sign in again.
- **Database:** Render's free disk is wiped on every restart, so accounts live
  in a free Postgres database (Supabase). The bot keeps them in memory and only
  writes when something changes.
- **Notifications:** every 5 minutes (`POLL_MINUTES`) the bot checks each
  signed-in person's upcoming evaluations. Render's free service sleeps after
  15 minutes without requests, and a sleeping service checks nothing, so a
  free pinger keeps it awake (step 6).

## Database schema

The bot creates these three tables on start (`CREATE TABLE IF NOT EXISTS`), in
Postgres when `DATABASE_URL` is set and in `ftbot.sqlite3` otherwise. Columns
marked encrypted hold Fernet ciphertext made with `SECRET_KEY`, so the
database alone does not reveal them.

### `users`: one row per signed-in Telegram user

| Column | Type | Meaning |
|---|---|---|
| `telegram_id` | BIGINT, primary key | Telegram user id (also the private chat id) |
| `intra_id` | BIGINT | 42 user id, from `/v2/me` |
| `login` | TEXT | 42 login, from `/v2/me` |
| `access_token` | TEXT, encrypted | 42 access token (lasts 2 hours) |
| `refresh_token` | TEXT, encrypted | 42 refresh token (replaced on every refresh) |
| `expires_at` | DOUBLE PRECISION | When the access token runs out (Unix time) |
| `notify` | BOOLEAN | Evaluation messages on or off (`/notify`) |
| `synced` | BOOLEAN | False until the first check, which records existing evaluations without messaging |
| `updated_at` | DOUBLE PRECISION | Last write (Unix time) |

### `seen`: which evaluation and slot events were already handled

| Column | Type | Meaning |
|---|---|---|
| `telegram_id` | BIGINT | Whose event |
| `key` | TEXT | `new:<scale team id>`, `remind:<scale team id>` or `slot:<slot start, Unix time>` |
| `created_at` | DOUBLE PRECISION | When it was recorded (Unix time) |

Primary key: (`telegram_id`, `key`). This stops the same message going out twice.

### `sent`: messages the bot sent, for `/catchup`

| Column | Type | Meaning |
|---|---|---|
| `telegram_id` | BIGINT | Who got it |
| `key` | TEXT | Same keys as `seen` |
| `text` | TEXT, encrypted | The message as sent |
| `created_at` | DOUBLE PRECISION | When it was sent (Unix time) |

Primary key: (`telegram_id`, `key`).

Rows in `seen` and `sent` older than 30 days are deleted once a day. `/logout`
deletes the person's rows in all three tables.

## Secrets

Secrets go into Render's **Environment** page, or a local `.env` file that is
in `.gitignore`. Never commit them and never paste them into a chat.

| Variable | Where it comes from |
|---|---|
| `TELEGRAM_BOT_TOKEN` | @BotFather, `/newbot` |
| `FT_CLIENT_ID`, `FT_CLIENT_SECRET` | Your 42 API app (step 2) |
| `SECRET_KEY` | Any long random string. Render generates it from `render.yaml`. |
| `DATABASE_URL` | Supabase's Session pooler string (step 3) |
| `WEBHOOK_SECRET` | Optional. Derived from `SECRET_KEY` when empty. |
| `BOT_TIMEZONE` | Optional. Default `Asia/Singapore`. |
| `POLL_MINUTES`, `REMIND_MINUTES` | Optional. Defaults 5 and 30. |

## 1. Create the Telegram bot

1. In Telegram, open @BotFather and send `/newbot`.
2. Pick a display name and a username ending in `bot`.
3. BotFather replies with a token. It goes into Render only.

## 2. Set up the 42 API app

1. Open https://profile.intra.42.fr/oauth/applications and open your app (or
   create one with **Register a new app**).
2. Set the **Redirect URI** to your Render address plus `/oauth/callback`,
   for example `https://ft-telegram-bot.onrender.com/oauth/callback`. It must
   match exactly. For local testing add `http://localhost:8080/oauth/callback`
   on a second line.
3. Under scopes, tick **public** and **projects** ("Manage teams, slots and all
   projects related stuff"). `/slots`, `/openslot` and `/closeslot` need
   `projects`.
4. Copy the UID into `FT_CLIENT_ID` and the SECRET into `FT_CLIENT_SECRET`.
   42 secrets expire after a while; when sign-in fails with a token error,
   generate a new secret on the same page and update Render.

## 3. Set up the database (Supabase, free)

1. In the Supabase dashboard, open your project and click **Connect** at the
   top.
2. Choose **Session pooler** and copy the string. It looks like
   `postgresql://postgres.<project-ref>:[YOUR-PASSWORD]@aws-…pooler.supabase.com:5432/postgres`.
   Use the Session pooler, not the direct connection: the direct one is
   IPv6-only on the free plan and Render cannot reach it.
3. Replace `[YOUR-PASSWORD]` with your database password. If you do not have
   it, use **Reset database password** in the same dialog. If the password has
   characters like `@`, `/` or `#`, percent-encode them.
4. Paste the full string into Render as `DATABASE_URL`. The bot creates its
   tables (see Database schema) on start.

Supabase pauses free projects after a week without activity. The bot touches
the database whenever tokens are refreshed and at least once a day, so it does
not go idle while the bot is awake.

## 4. Deploy on Render (free)

1. On Render, choose **New > Blueprint** and pick `gab-lee/ft_tele_bot`, or
   open your existing service. `render.yaml` sets the free plan, Singapore,
   Python and a generated `SECRET_KEY`.
2. On the service's **Environment** page, set `TELEGRAM_BOT_TOKEN`,
   `FT_CLIENT_ID`, `FT_CLIENT_SECRET` and `DATABASE_URL`. Check that
   `SECRET_KEY` is there; if not, add one (any long random string).
3. Deploy. Every push to `main` redeploys. On start the bot registers its
   webhook with Telegram at `https://<service>.onrender.com/telegram`.
4. Send `/start` to the bot and tap **Sign in with 42**.

## 5. Check it works

- `https://<service>.onrender.com/health` shows `ok`.
- `/evals` lists your upcoming evaluations.
- The first check after sign-in records your current evaluations without
  messaging you; later bookings and reminders arrive as messages.

## 6. Keep it awake for notifications (cron-job.org, free)

1. Create a free account at https://cron-job.org.
2. Add a cronjob for `https://<service>.onrender.com/health`, every 5 minutes.

Render gives each workspace 750 free instance hours a month and a month has at
most 744 hours, so one always-awake free service fits, as long as no other free
service in the same workspace is awake too. Without the pinger the bot still
answers commands (the first one after a sleep takes about a minute), but it only
sends evaluation messages while awake.

## Run it locally (optional)

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env   # then fill it in; leave WEBHOOK_URL and DATABASE_URL empty
.venv/bin/python -m ftbot
```

Locally the bot uses long polling, keeps accounts in `ftbot.sqlite3`, and
serves the sign-in return page on `http://localhost:8080`. Render and a local
copy cannot run at the same time with the same bot token: starting one switches
Telegram between webhook and polling.

## Other hosts

Any host works if the bot is reachable over HTTPS for the 42 sign-in return
page. Set `WEBHOOK_URL` to the public `https://` address and `PORT` to the port
the proxy forwards to. `Dockerfile` and `deploy/ft-telegram-bot.service`
(systemd) are included.

## Development

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest
.venv/bin/flake8 ftbot tests
.venv/bin/mypy ftbot tests
```

## Notes

- The intra rate limit is per app (about 2 requests a second and 1,200 an hour),
  shared by everyone using the bot. Each signed-in person costs about 12
  requests an hour at the default 5-minute check, so keep the group small or
  raise `POLL_MINUTES`.
- 42 access tokens last 2 hours. The bot refreshes them with the refresh token,
  which 42 replaces on every refresh.
- The 42 API behaviour for `/v2/me/slots` (needs the `projects` scope) and for
  opening slots (`POST /v2/slots` needs your own `slot[user_id]`) comes from a
  public project's recorded tests, not from 42's docs, which need a 42 sign-in.
- Logs keep the `httpx` logger at WARNING, because its request lines include the
  bot token in the URL.

## References

- 42 API documentation: https://api.intra.42.fr/apidoc (open it signed in to
  the intra). Check endpoints, scopes and parameters there before changing
  the bot's 42 API calls.
