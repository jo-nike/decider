"""G39 `kinship`: hand-worked gold fixtures and rendering checks (spec: specs/families/kinship.md)."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from s1bench.gens import get_generator
from s1bench.gens.g39_kinship import RELATIONS, fired_traps, relation
from tests.gens._fresh_checks import generated_pairs_are_consistent, render_both

GEN = get_generator("kinship")

# Anouk + Bruno -> Clara, Denis. Clara + Florent -> Esther. Gisèle + Denis -> Henri, Irène.
FAMILY: dict[str, Any] = {
    "sex": {
        "Anouk": "F",
        "Bruno": "M",
        "Clara": "F",
        "Denis": "M",
        "Florent": "M",
        "Esther": "F",
        "Gisèle": "F",
        "Henri": "M",
        "Irène": "F",
    },
    "couples": [["Anouk", "Bruno"], ["Clara", "Florent"], ["Gisèle", "Denis"]],
    "parents": {
        "Clara": ["Anouk", "Bruno"],
        "Denis": ["Anouk", "Bruno"],
        "Esther": ["Clara", "Florent"],
        "Henri": ["Gisèle", "Denis"],
        "Irène": ["Gisèle", "Denis"],
    },
}


def world(x: str, y: str, ask: list[str], claimed: str | None = None) -> dict[str, Any]:
    return {**copy.deepcopy(FAMILY), "pair": [x, y], "ask": ask, "claimed": claimed}


PAIRS = [
    ("Anouk", "Esther", "grandparent"),
    ("Esther", "Anouk", "grandchild"),
    ("Denis", "Esther", "aunt_or_uncle"),
    ("Henri", "Clara", "niece_or_nephew"),
    ("Esther", "Henri", "cousin"),
    ("Henri", "Irène", "sibling"),
    ("Clara", "Florent", "spouse"),
    ("Florent", "Esther", "parent"),
    ("Esther", "Florent", "child"),
    ("Florent", "Henri", "none_of_these"),  # uncle by marriage only
    ("Gisèle", "Esther", "none_of_these"),  # aunt by marriage only
    ("Florent", "Bruno", "none_of_these"),  # son-in-law
    ("Clara", "Gisèle", "none_of_these"),  # sisters-in-law
]


@pytest.mark.parametrize(("x", "y", "expected"), PAIRS, ids=[f"{x}_{y}" for x, y, _ in PAIRS])
def test_fixture_relation(x, y, expected):
    w = world(x, y, ["rel"])
    assert relation(w, x, y) == expected
    assert GEN.solve(copy.deepcopy(w)) == {"rel": expected}
    render_both(GEN, w, {"rel": expected})


def test_claims():
    # Denis is an uncle of Esther, not a niece or nephew of hers
    assert GEN.solve(world("Denis", "Esther", ["rel", "claim"], "aunt_or_uncle")) == {
        "rel": "aunt_or_uncle",
        "claim": True,
    }
    assert GEN.solve(world("Denis", "Esther", ["claim"], "niece_or_nephew")) == {"claim": False}
    # Florent is not an uncle of Henri by blood
    assert GEN.solve(world("Florent", "Henri", ["claim"], "aunt_or_uncle")) == {"claim": False}


def test_fixture_traps():
    assert fired_traps(world("Denis", "Esther", ["rel"]), "fair") == ["direction_reversed"]
    assert fired_traps(world("Florent", "Henri", ["rel"]), "stress") == ["marriage_counted_as_blood"]
    assert fired_traps(world("Henri", "Irène", ["rel"]), "fair") == []


def test_options_are_the_ten_relations():
    case = GEN.cases_for_world(5, 0)[0]
    for question in case.questions.values():
        if question["type"] == "choice":
            assert tuple(question["criteria"]) == RELATIONS


def test_generated_pairs():
    generated_pairs_are_consistent(GEN, n=30)
