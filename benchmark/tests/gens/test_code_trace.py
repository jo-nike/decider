"""G24 code_trace: hand-worked gold fixtures, sandbox checks and rendering checks.

Each fixture is a hand-written world; the expected gold is traced by hand in its comment.
"""

from __future__ import annotations

import json
import random
from functools import cache
from typing import Any

import pytest

from s1bench.gens.g24_code_trace import (
    FAIR_MAX_LINES,
    GENERATOR,
    NOUL_IDS,
    ProgramError,
    output_of,
    run_program,
    trap_report,
)
from s1bench.tokens import render


def _noul(program: list[str], qid: str = "check") -> dict[str, Any]:
    return {
        "mode": "noul",
        "focus": "aliasing",
        "template": "fixture",
        "program": program,
        "stress_program": program,
        "facts": [],
        "question": {"id": qid, "style": 0, "criteria": False},
        "options": None,
        "surface": {"file": "fixture.py", "team": "Fret Nordet tooling", "people": ["Josée", "Gaétan"]},
    }


def _choice(program: list[str], options: dict[str, str], qid: str = "output") -> dict[str, Any]:
    world = _noul(program, qid)
    world.update(mode="choice", options=options)
    return world


def test_alias_margin_of_exactly_zero_is_true():
    # route is the same list as stops, so stops becomes [3, 4, 5]; sum = 12; 12 >= 12 -> True.
    # A copy reading would give sum 7 -> False, so aliasing fires.
    program = ["stops = [3, 4]", "route = stops", "route.append(5)", "print(sum(stops) >= 12)"]
    assert GENERATOR.solve(_noul(program)) == {"check": True}
    assert trap_report(program)["fired"] == ["aliasing"]


def test_alias_strict_boundary_is_false():
    # Same list, sum 12; 12 > 12 -> False.
    program = ["stops = [3, 4]", "route = stops", "route.append(5)", "print(sum(stops) > 12)"]
    assert GENERATOR.solve(_noul(program, "flag")) == {"flag": False}


def test_rebinding_is_not_mutation_control():
    # route = route + [5] builds a new list; stops stays [3, 4], sum 7; 7 == 7 -> True.
    # The aliasing rewrite copies a list that is never mutated: shaped, does not fire.
    program = ["stops = [3, 4]", "route = stops", "route = route + [5]", "print(sum(stops) == 7)"]
    assert GENERATOR.solve(_noul(program)) == {"check": True}
    report = trap_report(program)
    assert report["fired"] == [] and report["shaped"] == ["aliasing"]


def test_range_end_choice():
    # range(2, 6) is 2, 3, 4, 5: total = 14 -> option "a". An inclusive reading gives 20.
    program = ["total = 0", "for i in range(2, 6):", "    total += i", "print(total)"]
    options = {"b": "20", "a": "14", "c": "15", "d": "9"}
    assert GENERATOR.solve(_choice(program, options)) == {"output": "a"}
    report = trap_report(program)
    assert report["fired"] == ["range_end"] and report["slips"]["range_end"] == "20"


def test_negative_floor_division_choice():
    # -16 // 6 = floor(-2.67) = -3; truncation toward zero would give -2. Gold "q".
    program = ["acc = -16", "per = 6", "share = acc // per", "print(share)"]
    options = {"p": "-2", "q": "-3", "r": "-2.67", "s": "3"}
    assert GENERATOR.solve(_choice(program, options, "line")) == {"line": "q"}
    assert trap_report(program)["slips"]["integer_division"] == "-2"


def test_slice_end_past_length_is_clamped_control():
    # "RMK-12"[2:40] is clamped to "K-12"; an inclusive end (41) gives the same line.
    program = ['code = "RMK-12"', "part = code[2:40]", "print(part)"]
    options = {"w": "K-12", "x": "K-1", "y": "MK-12", "z": "K-12X"}
    assert GENERATOR.solve(_choice(program, options, "shown")) == {"shown": "w"}
    report = trap_report(program)
    assert report["fired"] == [] and report["shaped"] == ["slicing"]


def test_smallest_program_one_line():
    # 7 // 2 = 3; 3 == 3 -> True. The rounding reading gives 4 (3.5 rounds up) -> False.
    program = ["print(7 // 2 == 3)"]
    assert GENERATOR.solve(_noul(program, "verdict")) == {"verdict": True}
    assert trap_report(program)["fired"] == ["integer_division"]


def test_function_mutates_callers_list():
    # push appends 5 to xs itself: n = 3 and len(xs) = 3 -> prints [3, 3] -> option "opt_2".
    program = [
        "def push(items, val):",
        "    items.append(val)",
        "    return len(items)",
        "xs = [1, 2]",
        "n = push(xs, 5)",
        "print([n, len(xs)])",
    ]
    options = {"opt_1": "[3, 2]", "opt_2": "[3, 3]", "opt_3": "[2, 2]", "opt_4": "[3, 4]"}
    assert GENERATOR.solve(_choice(program, options)) == {"output": "opt_2"}
    assert trap_report(program)["slips"]["aliasing"] == "[3, 2]"


def test_tie_on_equal_values_and_list_printing():
    # A tie for the maximum: max([4, 9, 9]) = 9 and sorted keeps both 9s: prints [4, 9, 9].
    program = ["vals = [9, 4, 9]", "print(sorted(vals))"]
    options = {"a": "[4, 9]", "b": "[4, 9, 9]", "c": "[9, 9, 4]", "d": "[9, 4, 9]"}
    assert GENERATOR.solve(_choice(program, options)) == {"output": "b"}


def test_choice_with_two_matching_options_is_rejected():
    with pytest.raises(ValueError):
        GENERATOR.solve(_choice(["print(1)"], {"a": "1", "b": "1", "c": "2", "d": "3"}))


def test_sandbox_rejects_imports_and_runaway_loops():
    with pytest.raises(ProgramError):
        run_program(["import os", "print(1)"])
    with pytest.raises(ProgramError):
        run_program(["n = 0", "while True:", "    n += 1", "print(n)"])
    with pytest.raises(ProgramError):
        run_program(["print(1)", "print(2)"])
    assert run_program(['print("Gaspé"[1:3])']) == ("as", "as")


# ---- rendering ----------------------------------------------------------------------------


@cache
def _pairs(n: int = 60) -> list[tuple[dict[str, Any], Any, Any]]:
    out = []
    for index in range(n):
        world = GENERATOR.sample_world(GENERATOR.world_rng(21, index), index)
        fair, stress = GENERATOR.cases_for_world(21, index)
        out.append((world, fair, stress))
    return out


@pytest.mark.parametrize("index", range(60))
def test_fair_has_precomputed_facts_and_stress_does_not(index):
    world, fair, stress = _pairs()[index]
    fair_text, stress_text = render(fair.request["state"]), render(stress.request["state"])
    assert world["facts"], "every program has a literal or constant to describe"
    for fact in world["facts"]:
        assert fact in fair_text
    assert " sets `" not in stress_text
    assert len(world["program"]) <= FAIR_MAX_LINES
    assert len(world["stress_program"]) > len(world["program"])
    assert output_of(world["stress_program"]) == output_of(world["program"])
    for line in world["program"]:  # JSON states escape quotes inside the source lines
        assert line in fair_text or json.dumps(line, ensure_ascii=False)[1:-1] in fair_text


def test_question_ids_and_options_match_across_regimes():
    for world, fair, stress in _pairs():
        assert fair.questions == stress.questions
        qid = world["question"]["id"]
        assert list(fair.questions) == [qid]
        question = fair.questions[qid]
        if world["mode"] == "noul":
            assert qid in NOUL_IDS and question["type"] == "noul"
            assert world["program"][-1].startswith("print(")
        else:
            assert question["type"] == "choice" and question["criteria"] == world["options"]
            assert len(question["criteria"]) == 4 and len(set(question["criteria"].values())) == 4
        for case in (fair, stress):
            assert case.meta.control == (not case.meta.traps)
            assert all(t.startswith(("shape:", "mode:")) for t in case.meta.tags)


def test_gold_does_not_always_sort_first():
    ranks = set()
    for _, fair, _ in _pairs():
        question = next(iter(fair.questions.values()))
        if question["type"] == "choice":
            ranks.add(sorted(question["criteria"]).index(next(iter(fair.gold.values())).answer))
    assert ranks == {0, 1, 2, 3}


def test_controls_are_at_least_a_quarter():
    cases = [c for _, fair, stress in _pairs() for c in (fair, stress)]
    assert sum(c.meta.control for c in cases) / len(cases) >= 0.25


def test_render_is_deterministic_per_regime():
    world = GENERATOR.sample_world(GENERATOR.world_rng(4, 2), 2)
    a = GENERATOR.render(world, "stress", random.Random("x"))
    b = GENERATOR.render(world, "stress", random.Random("x"))
    assert a.request == b.request
