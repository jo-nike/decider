"""G12 assignment: hand-worked gold fixtures and rendering checks.

Positions are indices into ``world["slots"]``; the expected gold of each fixture is derived by
hand in its comment, by eliminating assignments constraint by constraint.
"""

from __future__ import annotations

import copy
import random
from functools import cache
from typing import Any

import pytest

from s1bench.gens.g12_assignment import GENERATOR, _fired
from s1bench.tokens import render


def _world(
    theme: str, items: list[tuple[str, int | None]], slots: list[tuple[str, int]], cons: list[dict[str, Any]]
):
    return {
        "theme": theme,
        "items": [{"id": iid, "need": need} for iid, need in items],
        "slots": [{"id": sid, "rating": rating} for sid, rating in slots],
        "constraints": cons,
        "pattern": "fixture",
        "surface": {"seed": 5},
    }


def _in(item: str, *slots: str) -> dict[str, Any]:
    return {"kind": "in", "item": item, "slots": list(slots)}


def _not_in(item: str, *slots: str) -> dict[str, Any]:
    return {"kind": "not_in", "item": item, "slots": list(slots)}


def _fits(item: str) -> dict[str, Any]:
    return {"kind": "fits", "item": item}


def _rel(kind: str, a: str, b: str) -> dict[str, Any]:
    return {"kind": kind, "a": a, "b": b}


def test_smallest_case_three_items():
    # n = 3, doors d1 < d2 < d3. QT10 must be on d3. QT20 cannot take d1 -> {d2, d3} -> d2
    # (d3 is taken). QT30 gets the remaining d1. QT30's fits (need 380, every door >= 380) is
    # satisfied anywhere. Gold: qt10 d3, qt20 d2, qt30 d1.
    world = _world(
        "docks",
        [("QT10", None), ("QT20", None), ("QT30", 380)],
        [("d1", 380), ("d2", 400), ("d3", 420)],
        [_in("QT10", "d3"), _not_in("QT20", "d1"), _fits("QT30")],
    )
    assert GENERATOR.solve(world) == {"qt10": "d3", "qt20": "d2", "qt30": "d1"}


def test_fits_margin_of_zero_is_inclusive():
    # Clearances d1 400, d2 410, d3 395. RM41 needs 410: only d2 (410 >= 410, margin 0) fits.
    # RM52 cannot take d3 -> d1 (d2 taken). RM63 gets d3. Gold: rm41 d2, rm52 d1, rm63 d3.
    world = _world(
        "docks",
        [("RM41", 410), ("RM52", None), ("RM63", None)],
        [("d1", 400), ("d2", 410), ("d3", 395)],
        [_fits("RM41"), _not_in("RM52", "d3"), _rel("not_adjacent", "RM63", "RM52")],
    )
    assert GENERATOR.solve(world) == {"rm41": "d2", "rm52": "d1", "rm63": "d3"}
    # With d2 at 409 cm (margin -1) no door fits RM41: zero assignments, an invalid world.
    short = copy.deepcopy(world)
    short["slots"][1]["rating"] = 409
    with pytest.raises(ValueError, match="0 solutions"):
        GENERATOR.solve(short)


def test_order_comes_from_slot_position_not_route_number():
    # Routes leave in the order r77, r11, r14 (positions 0, 1, 2). Odile in {r77, r14} = {0, 2}.
    # Gaston before Odile: Odile at 0 is impossible, so Odile = 2 (r14). Maryse not r77 -> {1, 2}
    # -> 1 (r11). Gaston gets 0 (r77). By route number r11 would look earliest; it is not.
    world = _world(
        "routes",
        [("Gaston", None), ("Odile", None), ("Maryse", 30000)],
        [("r77", 30000), ("r11", 32500), ("r14", 35000)],
        [
            _in("Odile", "r77", "r14"),
            _rel("before", "Gaston", "Odile"),
            _not_in("Maryse", "r77"),
            _fits("Maryse"),
        ],
    )
    assert GENERATOR.solve(world) == {"gaston": "r77", "odile": "r14", "maryse": "r11"}
    # Traps by hand: Odile's own rules allow {0, 2}, earliest 0 is wrong -> obvious fires. Ignoring
    # "before", Odile at 0 is possible (Gaston 1/2, Maryse 2/1) -> indirect fires. One round:
    # before(Gaston, Odile) removes 0 from Odile (no earlier partner slot) -> Odile {2}; Gaston
    # {0, 1} earliest 0; Maryse {1, 2} earliest 1: all right -> chain does not fire.
    assert _fired(world) == ["obvious_slot_ruled_out", "indirect_constraint"]


SHIFT_DAYS = [("wed", 480), ("thu", 600), ("fri", 540), ("sat", 420)]


def _shift_world(with_odile_fit: bool) -> dict[str, Any]:
    cons = [
        _fits("Armand"),
        _rel("adjacent", "Armand", "Colette"),
        _not_in("Colette", "thu", "fri"),
        _rel("before", "Odile", "Fernand"),
        _rel("not_adjacent", "Fernand", "Colette"),
    ]
    if with_odile_fit:
        cons.append(_fits("Odile"))
    return _world(
        "shifts",
        [("Armand", 540), ("Colette", None), ("Fernand", None), ("Odile", 540 if with_odile_fit else None)],
        SHIFT_DAYS,
        cons,
    )


def test_adjacency_and_fit_boundary_on_days():
    # Days wed, thu, fri, sat = positions 0-3, bay minutes 480, 600, 540, 420.
    # Armand needs 540 -> {thu 600, fri 540 (margin 0)} = {1, 2}. Colette not thu/fri -> {0, 3}.
    # Armand 1: Colette adjacent -> 0 (wed). Left {2, 3}: Odile before Fernand -> Odile 2, Fernand 3.
    #   Fernand 3 vs Colette 0 not adjacent: ok. Odile needs 540: fri 540 fits. Valid.
    # Armand 2: Colette adjacent -> 3 (sat). Left {0, 1}: Odile 0, Fernand 1. Odile at wed 480 < 540
    #   fails. Unique gold: armand thu, colette wed, odile fri, fernand sat.
    assert GENERATOR.solve(_shift_world(True)) == {
        "armand": "thu",
        "colette": "wed",
        "fernand": "sat",
        "odile": "fri",
    }


def test_tie_without_the_deciding_constraint_is_rejected():
    # Without Odile's fit, both branches above survive (thu/wed/fri/sat and fri/sat/wed/thu):
    # two assignments tie, which a generated world never has; solve refuses it.
    with pytest.raises(ValueError, match="2 solutions"):
        GENERATOR.solve(_shift_world(False))


def test_five_item_chain():
    # Doors d11-d15 = positions 0-4. TR10 must be on d15. TR20 not d11/d12/d13 -> {d14, d15} -> d14.
    # TR40 next to TR20 -> {d13, d15} -> d13. TR50 not d11; left {d11, d12} -> TR50 d12, TR30 d11.
    # TR30 before TR40 (d11 < d13) holds. Gold: tr10 d15, tr20 d14, tr40 d13, tr50 d12, tr30 d11.
    world = _world(
        "docks",
        [("TR10", None), ("TR20", None), ("TR30", None), ("TR40", 400), ("TR50", None)],
        [("d11", 390), ("d12", 395), ("d13", 405), ("d14", 410), ("d15", 420)],
        [
            _in("TR10", "d15"),
            _not_in("TR20", "d11", "d12", "d13"),
            _rel("before", "TR30", "TR40"),
            _rel("adjacent", "TR40", "TR20"),
            _not_in("TR50", "d11"),
            _fits("TR40"),
        ],
    )
    assert GENERATOR.solve(world) == {
        "tr10": "d15",
        "tr20": "d14",
        "tr30": "d11",
        "tr40": "d13",
        "tr50": "d12",
    }


# ---- rendering ----------------------------------------------------------------------------


@cache
def _pairs(n: int = 40) -> list[tuple[dict[str, Any], Any, Any]]:
    out = []
    for index in range(n):
        world = GENERATOR.sample_world(GENERATOR.world_rng(21, index), index)
        fair, stress = GENERATOR.cases_for_world(21, index)
        out.append((world, fair, stress))
    return out


@pytest.mark.parametrize("index", range(40))
def test_fair_has_precomputed_fit_checks_and_stress_raw_values(index):
    world, fair, stress = _pairs()[index]
    fair_text, stress_text = render(fair.request["state"]), render(stress.request["state"])
    marker = {"docks": "fit check done", "routes": "weight check done", "shifts": "hours check done"}[
        world["theme"]
    ]
    fits = [c for c in world["constraints"] if c["kind"] == "fits"]
    assert fits
    assert fair_text.count(marker) == len(fits)
    assert "check done" not in stress_text
    unit = {"docks": " m", "routes": " t", "shifts": "-"}[world["theme"]]
    for item in world["items"]:
        if item["need"] is None:
            continue
        raw = {"docks": f"{item['need']} cm", "routes": f"{item['need']:,} kg"}.get(world["theme"])
        if raw:
            assert raw in stress_text and raw not in fair_text
    for slot in world["slots"]:
        if world["theme"] == "docks":
            assert f"{slot['rating'] / 100:.2f}{unit}" in stress_text
            assert f"{slot['rating'] / 100:.2f}{unit}" not in fair_text


def test_question_ids_options_and_mutex():
    for world, fair, stress in _pairs():
        assert fair.questions == stress.questions
        assert list(fair.questions) == [it["id"].lower() for it in world["items"]]
        slot_ids = sorted(s["id"] for s in world["slots"])
        for question in fair.questions.values():
            assert question["type"] == "choice" and sorted(question["criteria"]) == slot_ids
        golds = [fair.gold[q].answer for q in fair.questions]
        assert sorted(golds) == slot_ids  # jointly all-different, every slot used
        n = len(world["items"])
        assert len(fair.constraints) == n * n * (n - 1) // 2
        assert fair.meta.control == (not fair.meta.traps)
        assert fair.meta.traps == stress.meta.traps


def test_gold_does_not_always_sort_first():
    ranks = set()
    for _, fair, _ in _pairs():
        for qid, question in fair.questions.items():
            ranks.add(sorted(question["criteria"]).index(fair.gold[qid].answer))
    assert ranks == set(range(6))


def test_controls_and_traps_are_mixed():
    controls = sum(fair.meta.control for _, fair, _ in _pairs())
    assert 0.25 <= controls / len(_pairs()) <= 0.5
    traps = {t for _, fair, _ in _pairs() for t in fair.meta.traps}
    assert traps == {"obvious_slot_ruled_out", "indirect_constraint", "chain_deduction"}


def test_render_is_deterministic_per_regime():
    world = GENERATOR.sample_world(GENERATOR.world_rng(4, 2), 2)
    a = GENERATOR.render(world, "stress", random.Random("x"))
    b = GENERATOR.render(world, "stress", random.Random("x"))
    assert a.request == b.request
