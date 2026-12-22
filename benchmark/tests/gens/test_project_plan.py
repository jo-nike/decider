"""G33 `project_plan`: hand-worked gold fixtures and rendering checks (spec: specs/families/project_plan.md)."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from s1bench.gens import get_generator
from s1bench.gens.g33_project_plan import fired_traps, latest_finish, schedule
from tests.gens._fresh_checks import generated_pairs_are_consistent, render_both

GEN = get_generator("project_plan")
TASKS = [("A", 3, []), ("B", 2, ["A"]), ("C", 4, ["A"]), ("D", 1, ["B", "C"]), ("E", 5, [])]


def world(
    ask: list[str],
    *,
    deadline: int | None = None,
    probe: str | None = None,
    options: dict[str, int] | None = None,
) -> dict[str, Any]:
    return {
        "project": "office move",
        "tasks": [{"id": i, "name": f"step {i}", "days": d, "after": list(a)} for i, d, a in TASKS],
        "ask": ask,
        "deadline": deadline,
        "probe": probe,
        "finish_options": options,
        "style": 0,
    }


# Earliest finishes: A 3; B 3 + 2 = 5; C 3 + 4 = 7; D max(5, 7) + 1 = 8; E 5. Project finish: day 8.
FIXTURES: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    (
        "finish_is_the_longest_chain",
        world(["finish"], options={"A": 7, "B": 8, "C": 15, "D": 9}),
        {"finish": "B"},
    ),
    (
        "deadline_equal_to_finish_is_met",
        world(["finish", "meets"], deadline=8, options={"A": 7, "B": 8, "C": 15, "D": 9}),
        {"finish": "B", "meets": True},
    ),
    ("deadline_one_day_short", world(["meets"], deadline=7), {"meets": False}),
    # C is on the longest chain A > C > D: one more day moves the finish to 9.
    ("task_on_the_longest_chain_is_critical", world(["crit"], probe="C"), {"crit": True}),
    # B finishes at 5 but D waits for C until 7: B has 2 days of slack.
    ("task_with_slack_is_not_critical", world(["crit"], probe="B"), {"crit": False}),
    # E runs alone and ends at 5, three days before the project does.
    (
        "parallel_task_is_not_critical",
        world(["meets", "crit"], deadline=9, probe="E"),
        {"meets": True, "crit": False},
    ),
]


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_gold(name, w, expected):
    assert GEN.solve(copy.deepcopy(w)) == expected
    render_both(GEN, w, expected)


def test_schedule_and_latest_finish():
    tasks = FIXTURES[0][1]["tasks"]
    assert schedule(tasks) == {"A": (0, 3), "B": (3, 5), "C": (3, 7), "D": (7, 8), "E": (0, 5)}
    # latest finishes that keep day 8: D 8, C 7, B 7, A min(7 - 2, 7 - 4) = 3, E 8
    assert latest_finish(tasks) == {"A": 3, "B": 7, "C": 7, "D": 8, "E": 8}


def test_fixture_traps():
    w = FIXTURES[0][1]
    # serial sum 15 and first-prerequisite-only (D after B only: 6, so the project ends at 7) both miss 8
    assert fired_traps(w, "stress") == ["serial_sum", "first_prerequisite_only"]
    assert fired_traps(w, "fair") == []


def test_generated_pairs():
    generated_pairs_are_consistent(GEN)
