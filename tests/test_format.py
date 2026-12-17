from typing import Any

from ftbot import format as fmt


def test_duration_to_seconds() -> None:
    assert fmt.duration_to_seconds("03:12:45.123456") == 3 * 3600 + 12 * 60 + 45
    assert fmt.duration_to_seconds("bad") == 0


def test_valid_login() -> None:
    assert fmt.valid_login("gab-lee")
    assert not fmt.valid_login("../me")
    assert not fmt.valid_login("")


def test_logtime_total() -> None:
    stats = {"2026-12-15": "02:00:00", "2026-12-16": "01:30:00"}
    text = fmt.format_logtime("someone", stats, 7)
    assert "3h 30m" in text
    assert text.splitlines()[1].startswith("2026-12-16")


def test_projects_marks() -> None:
    projects: list[dict[str, Any]] = [
        {"project": {"name": "ft_printf"}, "status": "finished",
         "final_mark": 100, "validated?": True},
        {"project": {"name": "push_swap"}, "status": "in_progress"},
    ]
    text = fmt.format_projects("someone", projects)
    assert "ft_printf: 100 (passed)" in text
    assert "push_swap: in progress" in text


def test_evals_hidden_corrector() -> None:
    evals = [{"begin_at": "2026-12-18T10:00:00.000Z",
              "team": {"name": "team-1"}, "corrector": "invisible"}]
    assert "hidden" in fmt.format_evals("someone", evals)


from datetime import datetime, timedelta, timezone  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402

from ftbot.format import (  # noqa: E402
    i_evaluate, plan_notifications, slot_windows,
)

SG = ZoneInfo("Asia/Singapore")
NOW = datetime(2026, 12, 20, 6, 0, tzinfo=timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat().replace("+00:00", "Z")


def test_roles() -> None:
    assert i_evaluate({"corrector": {"login": "me"}}, "me")
    assert i_evaluate({"corrector": "invisible", "correcteds": "invisible"}, "me")
    assert not i_evaluate({"corrector": "invisible", "correcteds": []}, "me")


def test_first_check_is_silent_then_new_evals_are_sent() -> None:
    ev = {"id": 5, "begin_at": _iso(NOW + timedelta(days=1)),
          "corrector": "invisible", "correcteds": []}
    first = plan_notifications([ev], "me", set(), False, NOW, 30, SG)
    assert [(n.key, n.text) for n in first] == [("new:5", None)]
    later = plan_notifications([ev], "me", set(), True, NOW, 30, SG)
    assert later[0].text is not None and "evaluated" in later[0].text
    assert plan_notifications([ev], "me", {"new:5"}, True, NOW, 30, SG) == []


def test_reminder_once() -> None:
    ev = {"id": 6, "begin_at": _iso(NOW + timedelta(minutes=20)),
          "corrector": {"login": "me"}}
    notes = plan_notifications([ev], "me", {"new:6"}, True, NOW, 30, SG)
    assert [n.key for n in notes] == ["remind:6"]
    assert notes[0].text is not None and "20 min" in notes[0].text
    assert plan_notifications([ev], "me", {"new:6", "remind:6"}, True,
                              NOW, 30, SG) == []


def test_slot_chunks_merge_into_windows() -> None:
    def chunk(sid: int, start: int, booked: bool = False) -> dict[str, object]:
        b = NOW + timedelta(minutes=start)
        return {"id": sid, "begin_at": _iso(b),
                "end_at": _iso(b + timedelta(minutes=15)),
                "scale_team": {"id": 1} if booked else None}

    windows = slot_windows([chunk(2, 15, booked=True), chunk(1, 0),
                            chunk(3, 30), chunk(4, 120)])
    assert len(windows) == 2
    assert windows[0].free_ids == (1, 3) and windows[0].booked == 1
    assert windows[0].end == NOW + timedelta(minutes=45)
    assert windows[1].free_ids == (4,)


def test_catchup_text() -> None:
    from ftbot.format import format_catchup
    assert "No evaluation messages" in format_catchup([], 7, SG)
    text = format_catchup([(NOW.timestamp(), "Evaluation in 20 min:\nX")], 7, SG)
    assert "[Sun 20 Dec 14:00] Evaluation in 20 min: X" in text
