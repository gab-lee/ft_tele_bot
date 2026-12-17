"""A text version of the 42 holy graph, grouped by circle (rank).

The public 42 API does not say which circle a project belongs to, so the
circles are kept here by hand. Each circle is a list of items; an item with
several names means "any one of these" (for example a choice of project).

Sources:
- 42next (the newer Common Core with Python modules): read from a public
  copy of the intra holy graph (github.com/ZenidX/Projects42, web/cursus).
- Classic Common Core: the long-standing 42cursus layout.
Campuses can differ. Edit the lists below if yours does.

Whether a circle is done comes from the intra itself when it can
(the common-core-rank-NN quest); the project lists are only a guide.
"""

import re
from typing import Any

Item = tuple[str, ...]

NEXT_CIRCLES: list[list[Item]] = [
    [("Libft",)],
    [("ft_printf",), ("get_next_line",), ("push_swap",)],
    [("Born2beroot",), ("A-Maze-ing",),
     ("Python Module 00",), ("Python Module 01",), ("Python Module 02",),
     ("Python Module 03",), ("Python Module 04",),
     ("Python Module 05", "Python Module 05 bis"),
     ("Python Module 06", "Python Module 06 bis"),
     ("Python Module 07",), ("Python Module 08",),
     ("Python Module 09",), ("Python Module 10",),
     ("Exam Rank 02",)],
    [("Codexion",), ("Call Me Maybe",), ("Fly-in",), ("Exam Rank 03",)],
    [("NetPractice",), ("Pac-Man",), ("RAG against the machine",),
     ("Exam Rank 04",)],
    [("Inception",), ("Agent Smith",), ("The Answer Protocol",),
     ("tree_nity",), ("Exam Rank 05",)],
    [("ft_transcendence",), ("ft_resume",), ("Exam Rank 06",)],
]

CLASSIC_CIRCLES: list[list[Item]] = [
    [("Libft",)],
    [("ft_printf",), ("get_next_line",), ("Born2beroot",)],
    [("so_long", "FdF", "fract-ol"), ("pipex", "minitalk"), ("push_swap",),
     ("Exam Rank 02",)],
    [("Philosophers",), ("minishell",), ("Exam Rank 03",)],
    [("NetPractice",), ("cub3D", "miniRT"),
     ("CPP Module 00",), ("CPP Module 01",), ("CPP Module 02",),
     ("CPP Module 03",), ("CPP Module 04",), ("Exam Rank 04",)],
    [("Inception",), ("webserv", "ft_irc"),
     ("CPP Module 05",), ("CPP Module 06",), ("CPP Module 07",),
     ("CPP Module 08",), ("CPP Module 09",), ("Exam Rank 05",)],
    [("ft_transcendence",), ("Exam Rank 06",)],
]

CORE_CURSUS_ID = 21
RANK_RE = re.compile(r"common-core-rank-(\d+)$")
IN_PROGRESS = {"in_progress", "waiting_for_correction", "searching_a_group",
               "creating_group"}


def norm(text: str) -> str:
    text = text.lower()
    for prefix in ("42cursus-", "42next-"):
        if text.startswith(prefix):
            text = text[len(prefix):]
    return re.sub(r"[^a-z0-9]", "", text)


def _project_keys(pu: dict[str, Any]) -> set[str]:
    project = pu.get("project") or {}
    return {norm(str(project.get(k) or "")) for k in ("name", "slug")} - {""}


def _mark(pu: dict[str, Any] | None) -> str:
    """[x] validated, [~] in progress, [!] finished but not validated."""
    if pu is None:
        return "[ ]"
    status = pu.get("status")
    if status == "finished":
        return "[x]" if pu.get("validated?") else "[!]"
    if status in IN_PROGRESS:
        return "[~]"
    return "[ ]"


def _rank(pu: dict[str, Any] | None) -> int:
    order = {"[x]": 3, "[~]": 2, "[!]": 1, "[ ]": 0}
    return order[_mark(pu)]


def is_next(user: dict[str, Any], quests: list[dict[str, Any]]) -> bool:
    for qu in quests:
        if (qu.get("quest") or {}).get("slug") == "42next" and \
                qu.get("validated_at"):
            return True
    for pu in user.get("projects_users") or []:
        if any("pythonmodule" in key for key in _project_keys(pu)):
            return True
    return False


def ranks_done(quests: list[dict[str, Any]]) -> set[int]:
    done = set()
    for qu in quests:
        match = RANK_RE.search(str((qu.get("quest") or {}).get("slug", "")))
        if match and qu.get("validated_at"):
            done.add(int(match.group(1)))
    return done


def build_lines(user: dict[str, Any], quests: list[dict[str, Any]]) -> list[str]:
    core = [pu for pu in user.get("projects_users") or []
            if CORE_CURSUS_ID in (pu.get("cursus_ids") or [])
            and not (pu.get("project") or {}).get("parent_id")]
    by_key: dict[str, dict[str, Any]] = {}
    for pu in core:
        for key in _project_keys(pu):
            if _rank(pu) >= _rank(by_key.get(key)):
                by_key[key] = pu
    nxt = is_next(user, quests)
    circles = NEXT_CIRCLES if nxt else CLASSIC_CIRCLES
    quest_done = ranks_done(quests)
    used: set[int] = set()
    lines = [f"Holy graph for {user.get('login', '?')} "
             f"({'42next' if nxt else 'classic Common Core'})", ""]
    for n, items in enumerate(circles):
        rows = []
        all_done = True
        for names in items:
            best: dict[str, Any] | None = None
            label = " / ".join(names)
            for name in names:
                pu = by_key.get(norm(name))
                if pu is not None and _rank(pu) > _rank(best):
                    best, label = pu, name
            if best is not None:
                used.add(id(best))
            mark = _mark(best)
            all_done = all_done and mark == "[x]"
            score = best.get("final_mark") if best else None
            extra = f" {score}" if mark in ("[x]", "[!]") and score is not None else ""
            rows.append(f"  - {mark} {label}{extra}")
        done = n in quest_done or all_done
        lines.append(f"{'[x]' if done else '[ ]'} Circle {n}")
        lines += rows
    others = [pu for pu in core if id(pu) not in used]
    if others:
        lines += ["", "Other Common Core projects"]
        for pu in others:
            name = (pu.get("project") or {}).get("name", "?")
            lines.append(f"  - {_mark(pu)} {name}")
    lines += ["", "[x] done  [~] in progress  [!] failed  [ ] not started"]
    return lines


def format_holygraph(user: dict[str, Any], quests: list[dict[str, Any]]) -> str:
    return "\n".join(build_lines(user, quests))
