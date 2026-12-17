"""Turn 42 API data into short Telegram messages."""

import re
from datetime import datetime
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


def _when(value: str | None) -> str:
    if not value:
        return "?"
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt.astimezone().strftime("%a %d %b %H:%M")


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
