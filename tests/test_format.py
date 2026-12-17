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
