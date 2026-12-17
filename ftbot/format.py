"""Turn 42 API data into short Telegram messages."""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo
from typing import Any

LOGIN_RE = re.compile(r"^[a-z0-9-]{1,20}$")


def valid_login(login: str) -> bool:
    return bool(LOGIN_RE.match(login))


def duration_to_seconds(value: str) -> int:
    """Parse '03:12:45.123456' (as returned by locations_stats)."""
    parts = value.split(":")
    if len(parts) != 3:
        return 0
    hours, minutes = int(parts[0]), int(parts[1])
    seconds = float(parts[2])
    return int(hours * 3600 + minutes * 60 + seconds)


def hms(seconds: int) -> str:
    hours, rest = divmod(seconds, 3600)
    return f"{hours}h {rest // 60:02d}m"


def format_user(user: dict[str, Any]) -> str:
    lines = [f"{user.get('displayname', '')} ({user.get('login', '')})"]
    campus = user.get("campus") or []
    if campus:
        lines.append(f"Campus: {campus[0].get('name', '?')}")
    location = user.get("location")
    lines.append(f"Now at: {location}" if location else "Not logged in")
    for cu in user.get("cursus_users") or []:
        cursus = (cu.get("cursus") or {}).get("name", "?")
        level = cu.get("level", 0)
        lines.append(f"{cursus}: level {level:.2f}")
    lines.append(f"Eval points: {user.get('correction_point', 0)}")
    lines.append(f"Wallet: {user.get('wallet', 0)} ₳")
    return "\n".join(lines)


def format_logtime(login: str, stats: dict[str, str], days: int) -> str:
    total = sum(duration_to_seconds(v) for v in stats.values())
    lines = [f"Logtime for {login}, last {days} days: {hms(total)}"]
    for day in sorted(stats, reverse=True)[:14]:
        lines.append(f"{day}  {hms(duration_to_seconds(stats[day]))}")
    return "\n".join(lines)


STATUS_LABELS = {
    "finished": "done",
    "in_progress": "in progress",
    "waiting_for_correction": "waiting for evals",
    "searching_a_group": "looking for group",
    "creating_group": "creating group",
}


def format_projects(login: str, projects: list[dict[str, Any]]) -> str:
    if not projects:
        return f"No projects found for {login}."
    lines = [f"Projects for {login} (latest first):"]
    for pu in projects[:20]:
        name = (pu.get("project") or {}).get("name", "?")
        status = STATUS_LABELS.get(pu.get("status", ""), pu.get("status", ""))
        mark = pu.get("final_mark")
        if pu.get("status") == "finished" and mark is not None:
            ok = "passed" if pu.get("validated?") else "failed"
            lines.append(f"{name}: {mark} ({ok})")
        else:
            lines.append(f"{name}: {status}")
    return "\n".join(lines)


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _when(value: str | None, tz: tzinfo | None = None) -> str:
    dt = parse_time(value)
    if dt is None:
        return "?"
    return dt.astimezone(tz).strftime("%a %d %b %H:%M")


def format_evals(login: str, evals: list[dict[str, Any]]) -> str:
    if not evals:
        return f"No upcoming evaluations visible for {login}."
    lines = [f"Upcoming evaluations for {login}:"]
    for ev in evals[:10]:
        team = (ev.get("team") or {}).get("name", "?")
        corrector = ev.get("corrector")
        if isinstance(corrector, dict):
            who = corrector.get("login", "?")
        else:
            who = "hidden until it starts"
        lines.append(f"{_when(ev.get('begin_at'))}  {team}  (evaluator: {who})")
    return "\n".join(lines)


# ---- the signed-in person's own evaluations ------------------------------


def i_evaluate(st: dict[str, Any], my_login: str) -> bool:
    """True when the signed-in person is the evaluator in this scale team.

    Before an evaluation starts the intra hides the other side: the
    evaluator sees "invisible" instead of the team, and the evaluated side
    sees "invisible" instead of the evaluator.
    """
    corrector = st.get("corrector")
    if isinstance(corrector, dict):
        return corrector.get("login") == my_login
    return st.get("correcteds") == "invisible"


def describe_eval(st: dict[str, Any], my_login: str, tz: tzinfo) -> str:
    when = _when(st.get("begin_at"), tz)
    if i_evaluate(st, my_login):
        team = st.get("team")
        name = team.get("name") if isinstance(team, dict) else None
        return f"{when}  you evaluate" + (f" {name}" if name else "")
    corrector = st.get("corrector")
    who = corrector.get("login") if isinstance(corrector, dict) else None
    return f"{when}  you are evaluated" + (f" by {who}" if who else "")


def format_my_evals(login: str, evals: list[dict[str, Any]],
                    tz: tzinfo) -> str:
    if not evals:
        return "No upcoming evaluations."
    lines = [f"Upcoming evaluations for {login}:"]
    lines += [describe_eval(st, login, tz) for st in evals[:15]]
    return "\n".join(lines)


@dataclass(frozen=True)
class Note:
    key: str
    text: str | None  # None: record as seen without sending


def plan_notifications(evals: list[dict[str, Any]], login: str,
                       seen: set[str], synced: bool, now: datetime,
                       remind_minutes: int, tz: tzinfo) -> list[Note]:
    """Decide which messages to send for the current upcoming evaluations."""
    notes: list[Note] = []
    for st in evals:
        sid = st.get("id")
        begin = parse_time(st.get("begin_at"))
        if sid is None or begin is None:
            continue
        new_key, remind_key = f"new:{sid}", f"remind:{sid}"
        if new_key not in seen:
            text = None
            if synced:
                text = "New evaluation booked:\n" + describe_eval(st, login, tz)
            notes.append(Note(new_key, text))
        soon = now <= begin <= now + timedelta(minutes=remind_minutes)
        if soon and remind_key not in seen:
            minutes = max(1, int((begin - now).total_seconds() // 60))
            notes.append(Note(
                remind_key,
                f"Evaluation in {minutes} min:\n"
                + describe_eval(st, login, tz),
            ))
    return notes


# ---- the signed-in person's evaluation slots -----------------------------


@dataclass(frozen=True)
class Window:
    begin: datetime
    end: datetime
    free_ids: tuple[int, ...]  # chunks nobody has booked
    booked: int  # chunks someone has booked


def slot_windows(slots: list[dict[str, Any]]) -> list[Window]:
    """Merge the intra's 15-minute slot chunks into continuous windows."""
    chunks = []
    for slot in slots:
        begin, end = parse_time(slot.get("begin_at")), parse_time(slot.get("end_at"))
        if begin is None or end is None or slot.get("id") is None:
            continue
        chunks.append((begin, end, int(slot["id"]), slot.get("scale_team") is not None))
    chunks.sort()
    windows: list[Window] = []
    for begin, end, sid, booked in chunks:
        if windows and windows[-1].end == begin:
            last = windows[-1]
            windows[-1] = Window(
                last.begin, end,
                last.free_ids if booked else last.free_ids + (sid,),
                last.booked + (1 if booked else 0),
            )
        else:
            windows.append(Window(begin, end, () if booked else (sid,),
                                  1 if booked else 0))
    return windows


def format_windows(windows: list[Window], tz: tzinfo) -> str:
    if not windows:
        return "You have no open evaluation slots."
    lines = ["Your open evaluation slots:"]
    for n, w in enumerate(windows, 1):
        begin = w.begin.astimezone(tz)
        end = w.end.astimezone(tz)
        line = f"{n}. {begin:%a %d %b %H:%M} to {end:%H:%M}"
        if w.booked:
            line += " (partly booked)"
        lines.append(line)
    lines.append("Close one with /closeslot <number>.")
    return "\n".join(lines)


def format_catchup(history: list[tuple[float, str]], days: int,
                   tz: tzinfo) -> str:
    if not history:
        return f"No evaluation messages in the last {days} days."
    lines = [f"Evaluation messages from the last {days} days:"]
    for created, text in history[-30:]:
        sent = datetime.fromtimestamp(created, tz)
        body = text.replace("\n", " ")
        lines.append(f"[{sent:%a %d %b %H:%M}] {body}")
    if len(history) > 30:
        lines.append(f"Showing the latest 30 of {len(history)}.")
    return "\n".join(lines)
