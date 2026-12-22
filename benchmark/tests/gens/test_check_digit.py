"""G38 `check_digit`: hand-worked gold fixtures and rendering checks (spec: specs/families/check_digit.md)."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from s1bench.gens import get_generator
from s1bench.gens.g38_check_digit import fired_traps, is_valid, weighted_sum
from tests.gens._fresh_checks import generated_pairs_are_consistent, render_both

GEN = get_generator("check_digit")
SCHEME = {"prefixes": ["ON", "QC"], "digits": 6, "weights": [3, 1], "formula": "complement"}


def world(
    ask: list[str],
    *,
    probe: str | None = None,
    listed: list[str] | None = None,
    stem: str | None = None,
    formula: str = "complement",
) -> dict[str, Any]:
    return {
        "kind": "pallet tag",
        "scheme": {**SCHEME, "formula": formula},
        "ask": ask,
        "probe": probe,
        "listed": listed,
        "which_options": dict(zip("ABCD", listed, strict=True)) if listed else None,
        "stem": stem,
    }


# Body 123456 with weights 3, 1: 1*3 + 2*1 + 3*3 + 4*1 + 5*3 + 6*1 = 39. Complement: 10 - 9 = 1; plain: 9.
FIXTURES: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    ("valid_identifier", world(["valid"], probe="QC1234561"), {"valid": True}),
    ("wrong_check_digit", world(["valid"], probe="QC1234569"), {"valid": False}),
    (
        "plain_formula_uses_the_last_digit_of_the_sum",
        world(["valid"], probe="ON1234569", formula="plain"),
        {"valid": True},
    ),
    ("lowercase_prefix_is_invalid", world(["valid"], probe="qc1234561"), {"valid": False}),
    ("prefix_outside_the_list", world(["valid"], probe="NB1234561"), {"valid": False}),
    ("letter_in_the_body", world(["valid"], probe="QC12O4561"), {"valid": False}),
    # One digit too many is invalid even though 1234567 would give 3 + 2 + 9 + 4 + 15 + 6 + 21 = 60 -> 0.
    ("wrong_length", world(["valid"], probe="QC12345670"), {"valid": False}),
    # A sum ending in 0 gives check digit 0 under the complement formula: body 000000.
    (
        "sum_ending_in_zero",
        world(["valid", "digit"], probe="QC0000000", stem="ON000000"),
        {"valid": True, "digit": "0"},
    ),
    ("digit_completes_the_stem", world(["digit"], stem="ON123456"), {"digit": "1"}),
    (
        # Only C is valid: A has the plain-formula digit, B a foreign prefix, D a swapped pair
        # (213456: 6 + 1 + 9 + 4 + 15 + 6 = 41 -> check 9, not 1).
        "only_valid_one_of_four",
        world(
            ["valid", "which"], probe="NB1234561", listed=["QC1234569", "NB1234561", "QC1234561", "QC2134561"]
        ),
        {"valid": False, "which": "C"},
    ),
]


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_gold(name, w, expected):
    assert GEN.solve(copy.deepcopy(w)) == expected
    render_both(GEN, w, expected)


def test_sum_and_traps():
    assert weighted_sum("123456", [3, 1]) == 39
    assert weighted_sum("213456", [3, 1]) == 41
    by_name = {name: w for name, w, _ in FIXTURES}
    assert "format_only" in fired_traps(by_name["wrong_check_digit"], "stress")
    assert "check_digit_only" in fired_traps(by_name["prefix_outside_the_list"], "fair")
    assert "formula_swapped" in fired_traps(by_name["valid_identifier"], "fair")


def test_generated_identifiers():
    """In generated worlds exactly one listed identifier is valid and it is the gold."""
    seen = 0
    for index in range(120):
        w = GEN.sample_world(GEN.world_rng(17, index), index)
        if w["listed"]:
            good = [i for i in w["listed"] if is_valid(i, w["scheme"])]
            assert len(good) == 1
            assert w["which_options"][GEN.solve(w)["which"]] == good[0]
            seen += 1
    assert seen >= 20


def test_generated_pairs():
    generated_pairs_are_consistent(GEN)
