"""G46 `bom_build`: hand-worked gold fixtures and rendering checks (spec: specs/families/bom_build.md)."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from s1bench.gens import get_generator
from s1bench.gens.g46_bom_build import fired_traps
from tests.gens._fresh_checks import generated_pairs_are_consistent, render_both

GEN = get_generator("bom_build")


def world(ask: list[str], wanted: int | None = None, options: dict[str, int] | None = None) -> dict[str, Any]:
    return {
        "site": "Granby",
        "product": "desk lamp",
        "parts": [
            {"id": "m4_bolt", "per_unit": 4, "packs": 3, "pack_size": 25, "reserved": 10},
            {"id": "base_plate", "per_unit": 1, "packs": 20, "pack_size": 1, "reserved": 0},
            {"id": "led_module", "per_unit": 2, "packs": 5, "pack_size": 6, "reserved": 0},
            {"id": "shade", "per_unit": 1, "packs": 2, "pack_size": 12, "reserved": 5},
        ],
        "ask": ask,
        "wanted": wanted,
        "unit_options": options,
    }


# M4 bolts: 3 * 25 - 10 = 65 pieces, 65 // 4 = 16 units. Base plates: 20 -> 20. LED modules: 5 * 6 = 30,
# 30 // 2 = 15. Shades: 24 - 5 = 19 -> 19. Buildable: 15, limited by the LED modules.
FIXTURES: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    (
        "units_and_limiting_part",
        world(["units", "limit"], options={"A": 16, "B": 15, "C": 19, "D": 20}),
        {"units": "B", "limit": "led_module"},
    ),
    ("exactly_enough", world(["limit", "enough"], wanted=15), {"limit": "led_module", "enough": True}),
    (
        "one_unit_short",
        world(["units", "enough"], wanted=16, options={"A": 16, "B": 15, "C": 19, "D": 20}),
        {"units": "B", "enough": False},
    ),
]


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_gold(name, w, expected):
    assert GEN.solve(copy.deepcopy(w)) == expected
    render_both(GEN, w, expected)


def test_fixture_traps():
    w = FIXTURES[0][1]
    # the part with the fewest pieces available is the shade (19), which is not the limiting part
    assert fired_traps(w, "fair") == ["lowest_stock_limits"]
    # reading packs as pieces: 3 bolts -> 0 units
    assert "packs_read_as_pieces" in fired_traps(w, "stress")
    # ignoring reservations changes nothing here (LED modules have none and still limit at 15)
    assert "reservation_ignored" not in fired_traps(w, "stress")


def test_generated_worlds_have_one_limiting_part():
    from s1bench.gens.g46_bom_build import available, coverage

    for index in range(100):
        w = GEN.sample_world(GEN.world_rng(31, index), index)
        covers = sorted(coverage(p) for p in w["parts"])
        assert covers[0] < covers[1] and covers[0] >= 1
        assert all(available(p) >= 0 for p in w["parts"])


def test_generated_pairs():
    generated_pairs_are_consistent(GEN)
