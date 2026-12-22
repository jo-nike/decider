"""G37 `grade_policy`: hand-worked gold fixtures and rendering checks (spec: specs/families/grade_policy.md)."""

from __future__ import annotations

import copy
from fractions import Fraction
from typing import Any

import pytest

from s1bench.gens import get_generator
from s1bench.gens.g37_grade_policy import course_mark, fired_traps
from tests.gens._fresh_checks import generated_pairs_are_consistent, render_both

GEN = get_generator("grade_policy")


def world(midterm: int, hurdle: int | None, ask: list[str]) -> dict[str, Any]:
    def items(prefix: str, scores: list[tuple[int, int]]) -> list[dict[str, Any]]:
        return [{"label": f"{prefix} {i + 1}", "score": s, "days_late": d} for i, (s, d) in enumerate(scores)]

    return {
        "course": "Statistics 201",
        "student": "Maude",
        "components": [
            {
                "name": "quizzes",
                "weight": 20,
                "drop_lowest": True,
                "items": items("quiz", [(80, 0), (60, 0), (90, 0), (70, 0), (50, 0)]),
            },
            {
                "name": "assignments",
                "weight": 30,
                "drop_lowest": False,
                "items": items("assignment", [(90, 1), (70, 0)]),
            },
            {
                "name": "midterm",
                "weight": 20,
                "drop_lowest": False,
                "items": items("midterm", [(midterm, 0)]),
            },
            {
                "name": "final exam",
                "weight": 30,
                "drop_lowest": False,
                "items": items("final exam", [(45, 0)]),
            },
        ],
        "late_penalty": 10,
        "bands": [50, 60, 70, 80],
        "hurdle": None if hurdle is None else {"component": "final exam", "min": hurdle},
        "ask": ask,
    }


# Quizzes: drop 50 -> (80 + 60 + 90 + 70) / 4 = 75. Assignments: 90 - 10 = 80 and 70 -> 75. Final 45.
# Course mark = 0.2 * 75 + 0.3 * 75 + 0.2 * midterm + 0.3 * 45 = 51 + 0.2 * midterm.
FIXTURES: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    # midterm 65 -> 64: level 2 (60 to below 70). The final exam (45) misses the hurdle of 50 -> fail.
    ("hurdle_fails_a_passing_mark", world(65, 50, ["band", "pass"]), {"band": 2, "pass": False}),
    # no hurdle: 64 >= 50 -> pass
    ("no_hurdle", world(65, None, ["band", "pass"]), {"band": 2, "pass": True}),
    # midterm 95 -> exactly 70: the bound belongs to the upper band (level 3); hurdle 45 is met exactly
    ("mark_exactly_on_a_bound", world(95, 45, ["band", "pass"]), {"band": 3, "pass": True}),
    # midterm 94 -> 69.8: still level 2, nothing is rounded
    ("just_below_a_bound_is_not_rounded", world(94, None, ["band"]), {"band": 2}),
]


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_gold(name, w, expected):
    assert GEN.solve(copy.deepcopy(w)) == expected
    render_both(GEN, w, expected)


def test_marks_and_traps():
    by_name = {name: w for name, w, _ in FIXTURES}
    assert course_mark(by_name["hurdle_fails_a_passing_mark"]) == 64
    assert course_mark(by_name["just_below_a_bound_is_not_rounded"]) == Fraction(349, 5)
    assert fired_traps(by_name["hurdle_fails_a_passing_mark"], "fair") == ["hurdle_ignored"]
    assert fired_traps(by_name["just_below_a_bound_is_not_rounded"], "fair") == ["mark_rounded"]
    # keeping the 50 quiz gives quizzes 70 and a mark of 69 instead of 70: level 2
    assert "lowest_not_dropped" in fired_traps(by_name["mark_exactly_on_a_bound"], "stress")


def test_generated_pairs():
    generated_pairs_are_consistent(GEN)
