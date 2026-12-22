"""Checks shared by the G28-G47 family tests (not collected: the name does not start with ``test_``)."""

from __future__ import annotations

import copy
import random
from typing import Any

from s1bench.gens.base import Generator


def render_both(gen: Generator, world: dict[str, Any], expected: dict[str, Any]) -> None:
    """A hand-written world renders in both regimes with the same questions, one per gold answer."""
    questions = []
    for regime in ("fair", "stress"):
        rendered = gen.render(copy.deepcopy(world), regime, random.Random(0))
        assert set(rendered.request["questions"]) == set(expected)
        assert rendered.control == (not rendered.traps)
        assert 1 <= rendered.difficulty <= 5
        questions.append(rendered.request["questions"])
    assert questions[0] == questions[1]


def generated_pairs_are_consistent(gen: Generator, n: int = 40, seed: int = 21) -> None:
    """Generated worlds: fair then stress, identical questions, control exactly when no trap fires."""
    for index in range(n):
        fair, stress = gen.cases_for_world(seed, index)
        assert (fair.regime, stress.regime) == ("fair", "stress")
        assert fair.questions == stress.questions
        assert fair.request["state"] != stress.request["state"]
        for case in (fair, stress):
            assert case.meta.control == (not case.meta.traps)
            for question in case.questions.values():
                assert len(str(question["instructions"]).split()) <= 25
