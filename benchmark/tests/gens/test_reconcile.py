"""G41 `reconcile`: hand-worked gold fixtures and rendering checks (spec: specs/families/reconcile.md)."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from s1bench.gens import get_generator
from s1bench.gens.g41_reconcile import fired_traps, totals
from tests.gens._fresh_checks import generated_pairs_are_consistent, render_both

GEN = get_generator("reconcile")


def world(
    first: list[tuple[str, int]],
    second: list[tuple[str, int]],
    ask: list[str],
    probe: str | None = None,
    options: dict[str, str | None] | None = None,
) -> dict[str, Any]:
    return {
        "site": "Roberval",
        "doc_first": "purchase order",
        "doc_second": "delivery note",
        "first": [{"sku": s, "qty": q} for s, q in first],
        "second": [{"sku": s, "qty": q} for s, q in second],
        "ask": ask,
        "probe": probe,
        "absent_options": options,
    }


ORDER = [("KT-1001", 5), ("BX-2002", 3), ("V0-1180", 4), ("LM-3003", 2)]
NOTE = [("KT-1001", 2), ("BX-2002", 4), ("VO-1180", 4), ("KT-1001", 3)]

FIXTURES: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    (
        # KT-1001: 5 ordered, 2 + 3 delivered on two lines -> same. Disagreeing: BX-2002 (3 vs 4),
        # V0-1180 (order only), VO-1180 (note only, a lookalike with the letter O), LM-3003 (order only):
        # four -> level 3.
        "split_lines_add_up",
        world(ORDER, NOTE, ["same", "level"], "KT-1001"),
        {"same": True, "level": 3},
    ),
    # V0-1180 (zero) is not on the note; VO-1180 (letter O) is a different SKU.
    ("lookalike_is_a_different_sku", world(ORDER, NOTE, ["same"], "V0-1180"), {"same": False}),
    (
        # Without LM-3003 the only ordered SKU absent from the note is V0-1180.
        "absent_sku",
        world(
            ORDER[:3],
            NOTE,
            ["same", "absent"],
            "BX-2002",
            {"A": "BX-2002", "B": "KT-1001", "C": None, "D": "V0-1180"},
        ),
        {"same": False, "absent": "D"},
    ),
    (
        # Everything ordered appears on the note (one quantity differs): the "none absent" option.
        "nothing_absent",
        world(
            ORDER[:2],
            [("BX-2002", 3), ("KT-1001", 4)],
            ["absent", "same"],
            "KT-1001",
            {"A": "BX-2002", "B": None, "C": "KT-1001"},
        ),
        {"absent": "B", "same": False},
    ),
    # Identical documents in different order: no disagreement.
    (
        "documents_agree",
        world(ORDER[:2], [("BX-2002", 1), ("KT-1001", 5), ("BX-2002", 2)], ["level"]),
        {"level": 0},
    ),
    # One extra SKU on the note only: exactly one disagreement.
    (
        "extra_sku_on_second_document",
        world(ORDER[:2], [("BX-2002", 3), ("KT-1001", 5), ("RZ-9", 1)], ["level"]),
        {"level": 1},
    ),
]


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_gold(name, w, expected):
    assert GEN.solve(copy.deepcopy(w)) == expected
    render_both(GEN, w, expected)


def test_totals_and_traps():
    by_name = {name: w for name, w, _ in FIXTURES}
    assert totals(by_name["split_lines_add_up"]["second"]) == {"KT-1001": 5, "BX-2002": 4, "VO-1180": 4}
    assert "split_lines_not_added" in fired_traps(by_name["split_lines_add_up"], "stress")
    assert "split_lines_not_added" not in fired_traps(by_name["split_lines_add_up"], "fair")
    assert fired_traps(by_name["lookalike_is_a_different_sku"], "fair") == ["lookalike_treated_as_same"]


def test_generated_pairs():
    generated_pairs_are_consistent(GEN)
