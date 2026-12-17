"""The button menu behind /openslot: day, start time, length, confirm.

Each step is a pure function that returns the prompt and the rows of
(label, callback data) buttons, so it can be tested without Telegram.
Callback data stays well under Telegram's 64-byte limit.

The limits follow the intra's own slot form, since the 42 API docs do not
list them: start at least 30 minutes from now, on a quarter hour, up to 14
days ahead, at least 1 hour long. If the intra refuses a slot anyway, its
error is shown to the person.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta, tzinfo

LEAD_MINUTES = 30
DAYS_AHEAD = 14
LENGTHS = (60, 90, 120, 180, 240)

Button = tuple[str, str]


@dataclass(frozen=True)
class Step:
    text: str
    rows: list[list[Button]]


def earliest_start(now: datetime) -> datetime:
    """Now plus the lead time, rounded up to the next quarter hour."""
    t = now + timedelta(minutes=LEAD_MINUTES)
    floor = t.replace(minute=t.minute - t.minute % 15, second=0,
                      microsecond=0)
    return floor if floor == t else floor + timedelta(minutes=15)


def _day(code: str) -> date:
    return datetime.strptime(code, "%Y%m%d").date()


def _chunk(buttons: list[Button], size: int) -> list[list[Button]]:
    return [buttons[i:i + size] for i in range(0, len(buttons), size)]


def _footer(back: str | None) -> list[Button]:
    row = [("Back", back)] if back else []
    return row + [("Cancel", "cancel")]


def day_step(now: datetime) -> Step:
    first = earliest_start(now).date()
    days = [first + timedelta(days=n) for n in range(DAYS_AHEAD)]
    today = now.date()
    buttons = []
    for d in days:
        label = ("Today" if d == today else
                 "Tomorrow" if d == today + timedelta(days=1) else
                 d.strftime("%a %d %b"))
        buttons.append((label, f"os:d:{d:%Y%m%d}"))
    return Step("Open an evaluation slot. Pick the day:",
                _chunk(buttons, 3) + [_footer(None)])


def hour_step(now: datetime, day_code: str) -> Step | None:
    day = _day(day_code)
    first = earliest_start(now)
    hours = [h for h in range(24)
             if datetime.combine(day, datetime.min.time(), first.tzinfo)
             + timedelta(hours=h, minutes=45) >= first]
    if not hours:
        return None
    buttons = [(f"{h:02d}:00", f"os:h:{day_code}:{h:02d}") for h in hours]
    return Step(f"{day:%a %d %b}. Pick the start hour:",
                _chunk(buttons, 4) + [_footer("os:days")])


def minute_step(now: datetime, day_code: str, hour: str) -> Step | None:
    day = _day(day_code)
    first = earliest_start(now)
    base = datetime.combine(day, datetime.min.time(), first.tzinfo) \
        + timedelta(hours=int(hour))
    starts = [base + timedelta(minutes=m) for m in (0, 15, 30, 45)]
    starts = [s for s in starts if s >= first]
    if not starts:
        return None
    buttons = [(f"{s:%H:%M}", f"os:m:{day_code}:{s:%H%M}") for s in starts]
    return Step(f"{day:%a %d %b}. Pick the start time:",
                [buttons, _footer(f"os:d:{day_code}")])


def start_of(day_code: str, hhmm: str, tz: tzinfo) -> datetime:
    return datetime.strptime(f"{day_code}{hhmm}", "%Y%m%d%H%M") \
        .replace(tzinfo=tz)


def length_step(now: datetime, day_code: str, hhmm: str,
                tz: tzinfo) -> Step | None:
    begin = start_of(day_code, hhmm, tz)
    if begin < earliest_start(now):
        return None
    buttons = []
    for minutes in LENGTHS:
        end = begin + timedelta(minutes=minutes)
        label = f"{minutes // 60}h{minutes % 60:02d}".replace("h00", "h")
        buttons.append((f"{label} (to {end:%H:%M})",
                        f"os:c:{int(begin.timestamp())}:{minutes}"))
    return Step(f"{begin:%a %d %b %H:%M}. Pick how long:",
                _chunk(buttons, 2) + [_footer(f"os:h:{day_code}:{hhmm[:2]}")])


def confirm_step(now: datetime, start_ts: int, minutes: int,
                 tz: tzinfo) -> Step | None:
    begin = datetime.fromtimestamp(start_ts, tz)
    if begin < earliest_start(now) or minutes not in LENGTHS:
        return None
    end = begin + timedelta(minutes=minutes)
    day_code, hhmm = f"{begin:%Y%m%d}", f"{begin:%H%M}"
    text = (f"Open an evaluation slot on {begin:%a %d %b %H:%M} to "
            f"{end:%H:%M}? Other students can then book you to evaluate "
            "them.")
    return Step(text, [[("Open slot", f"open:{start_ts}:{minutes}")],
                       _footer(f"os:m:{day_code}:{hhmm}")])
