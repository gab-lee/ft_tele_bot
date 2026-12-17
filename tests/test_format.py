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
    assert text.splitlines()[2].startswith("2026-12-16")


def test_projects_marks() -> None:
    projects: list[dict[str, Any]] = [
        {"project": {"name": "ft_printf"}, "status": "finished",
         "final_mark": 100, "validated?": True},
        {"project": {"name": "push_swap"}, "status": "in_progress"},
    ]
    text = fmt.format_projects("someone", projects)
    assert "ft_printf  100 (passed)" in text
    assert "push_swap  in progress" in text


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
    assert "Sun 20 Dec 14:00  Evaluation in 20 min: X" in text


def test_split_message_keeps_lines_whole() -> None:
    text = "\n".join(f"line {n:03d}" for n in range(1000))
    parts = fmt.split_message(text, limit=100)
    assert all(len(p) <= 100 for p in parts)
    assert "\n".join(parts) == text
    assert fmt.split_message("") == [""]


def _sg_user() -> dict[str, Any]:
    return {
        "login": "gab-lee", "id": 7, "correction_point": 4, "wallet": 10,
        "campus": [{"id": 64, "name": "Singapore"}],
        "campus_users": [{"campus_id": 64, "is_primary": True}],
        "cursus_users": [
            {"cursus_id": 9, "level": 8.5, "cursus": {"id": 9}},
            {"cursus_id": 21, "level": 3.42, "grade": "Learner",
             "begin_at": "2026-09-01T01:00:00.000Z",
             "blackholed_at": "2027-01-10T01:00:00.000Z",
             "cursus": {"id": 21}},
        ],
        "projects_users": [
            {"status": "finished", "validated?": True, "final_mark": 125,
             "marked_at": "2026-10-01T00:00:00Z", "cursus_ids": [21],
             "project": {"name": "Libft", "parent_id": None}},
            {"status": "in_progress", "cursus_ids": [21],
             "project": {"name": "ft_printf", "parent_id": None}},
            {"status": "finished", "validated?": False, "final_mark": 0,
             "cursus_ids": [21], "project": {"name": "get_next_line"}},
            {"status": "finished", "validated?": True, "final_mark": 100,
             "cursus_ids": [9], "project": {"name": "C Piscine Shell 00"}},
        ],
    }


def test_primary_campus_and_stats() -> None:
    user = _sg_user()
    assert fmt.primary_campus(user) == (64, "Singapore")
    quests: list[dict[str, Any]] = [
        {"quest": {"slug": "common-core-rank-00"},
         "validated_at": "2026-10-01T00:00:00Z"},
        {"quest": {"slug": "common-core-rank-01"}, "validated_at": None},
    ]
    assert fmt.milestone_reached(quests) == 0
    now = datetime(2026, 12, 17, 1, 0, tzinfo=timezone.utc)
    text = fmt.format_stats(user, quests, now, SG)
    assert text.splitlines()[:2] == ["===Stats gab-lee", "Level        3.42"]
    assert "rank 00 validated" in text
    assert "Blackhole    10 Jan 2027 (24 days left)" in text
    assert "15 weeks" in text


def test_exams_and_peek() -> None:
    exams = [{"name": "Exam Rank 02", "begin_at": "2026-12-18T06:00:00Z",
              "end_at": "2026-12-18T09:00:00Z", "location": "c3",
              "max_people": 40, "nbr_subscribers": 12}]
    text = fmt.format_exams("Singapore", exams, SG)
    assert "Fri 18 Dec 14:00-17:00  Exam Rank 02, c3, 12/40 signed up" in text
    assert "No upcoming exams" in fmt.format_exams("Singapore", [], SG)
    many = fmt.format_exams("Singapore", exams * 6, SG)
    assert many.splitlines()[0] == "===Exams Singapore (next 4)"
    assert len(many.splitlines()) == 5
    peek = fmt.format_peek("Singapore", [
        {"host": "c2r1s2", "user": {"login": "bbb"}},
        {"host": "c1r1s1", "user": {"login": "aaa"}},
    ])
    assert peek.splitlines() == ["===Peek Singapore (2 online)",
                                 "c1r1s1  aaa", "c2r1s2  bbb"]


def test_block_aligns_labels() -> None:
    text = fmt.block("Stats x", [("Level", "1.00"), ("Eval points", "3")])
    assert text.splitlines() == ["===Stats x", "Level        1.00",
                                 "Eval points  3"]


def test_clear_batches() -> None:
    batches = fmt.clear_batches(250, span=250, size=100)
    assert [len(b) for b in batches] == [100, 100, 50]
    assert batches[0] == list(range(151, 251))
    assert batches[-1][0] == 1
    assert fmt.clear_batches(3) == [[1, 2, 3]]


def test_slot_reminders() -> None:
    from zoneinfo import ZoneInfo
    sg = ZoneInfo("Asia/Singapore")
    now = datetime(2026, 12, 17, 3, 0, tzinfo=timezone.utc)
    soon = fmt.Window(now + timedelta(minutes=20),
                      now + timedelta(minutes=80), (1, 2), 0)
    later = fmt.Window(now + timedelta(hours=3), now + timedelta(hours=4),
                       (3,), 1)
    notes = fmt.plan_slot_reminders([soon, later], set(), now, 30, sg)
    assert len(notes) == 1
    assert notes[0].text is not None
    assert "starts in 20 min" in notes[0].text
    assert "Thu 17 Dec 11:20 to 12:20" in notes[0].text
    assert "Nobody has booked" in notes[0].text
    assert fmt.plan_slot_reminders([soon], {notes[0].key}, now, 30, sg) == []
