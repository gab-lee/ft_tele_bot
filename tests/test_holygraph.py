from typing import Any

from ftbot import holygraph


def _pu(name: str, status: str, ok: bool | None = None, mark: int | None = None,
        slug: str = "") -> dict[str, Any]:
    return {"status": status, "validated?": ok, "final_mark": mark,
            "cursus_ids": [21],
            "project": {"name": name, "slug": slug, "parent_id": None}}


def _user() -> dict[str, Any]:
    return {"login": "gab-lee", "projects_users": [
        _pu("Libft", "finished", True, 125),
        _pu("ft_printf", "finished", True, 100),
        _pu("get_next_line", "finished", True, 110),
        _pu("push_swap", "finished", True, 84),
        _pu("Python Module 00", "finished", True, 100,
            slug="42next-python-module-00"),
        _pu("Python Module 03", "in_progress"),
        _pu("Python Module 05 bis", "finished", False, 0,
            slug="python-module-05-bis"),
        _pu("C Piscine Shell 00", "finished", True, 100),
    ]}


def test_next_graph_checklist() -> None:
    quests = [{"quest": {"slug": "common-core-rank-00"},
               "validated_at": "2026-10-01T00:00:00Z"}]
    lines = holygraph.build_lines(_user(), quests)
    text = "\n".join(lines)
    assert lines[0] == "===Holygraph gab-lee (42next)"
    assert "[x] Circle 0\n  - [x] Libft 125" in text
    # circle 1: every project validated, quest not yet recorded
    assert "[x] Circle 1\n  - [x] ft_printf 100" in text
    assert "[ ] Circle 2\n  - [ ] Born2beroot" in text
    assert "  - [x] Python Module 00 100" in text
    assert "  - [~] Python Module 03" in text
    assert "  - [!] Python Module 05 bis 0" in text
    assert "  - [ ] Python Module 06 / Python Module 06 bis" in text
    assert "[ ] Circle 6" in text
    assert "Other Common Core projects\n  - [x] C Piscine Shell 00" in text


def test_classic_graph_when_no_python() -> None:
    user = {"login": "x", "projects_users": [
        _pu("Libft", "finished", True, 100),
        _pu("minitalk", "in_progress")]}
    text = holygraph.format_holygraph(user, [])
    assert "(classic Common Core)" in text
    assert "  - [~] minitalk" in text
    assert "  - [ ] so_long / FdF / fract-ol" in text


def test_next_circle_2_leaves_out_modules_07_and_08() -> None:
    names = [n for item in holygraph.NEXT_CIRCLES[2] for n in item]
    assert "Python Module 07" not in names
    assert "Python Module 08" not in names
    assert "Python Module 09" in names
