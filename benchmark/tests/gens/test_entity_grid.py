"""G11 entity_grid: hand-worked gold fixtures, trap readers and rendering checks.

Fixtures use the `rebate` theme with review date 2026-06-01. Row helper ``_row`` fills every theme
field; only the fields a rule reads matter. The expected gold is derived by hand in each comment.
"""

from __future__ import annotations

import random
from functools import cache
from typing import Any

import pytest

from s1bench.gens.g11_entity_grid import GENERATOR, QIDS, THEMES, _days, _fired, _lookalike
from s1bench.tokens import render

AS_OF = "2026-06-01"


def _row(
    entity_id: str,
    purchases: int = 1000,
    *,
    credits: int = 1000,
    visits: int = 10,
    region: str = "Estrie",
    tier: str = "gold",
    joined: str = "2025-01-01",
    correction: bool = False,
) -> dict[str, Any]:
    return {
        "id": entity_id,
        "correction": correction,
        "numbers": {
            "purchases": {"total": purchases, "parts": [purchases]},
            "credits": {"total": credits, "parts": [credits]},
            "visits": {"total": visits, "parts": [visits]},
        },
        "categories": {"region": region, "tier": tier},
        "dates": {"joined": joined, "last_order": "2026-05-01"},
    }


def _world(
    conditions: list[dict[str, Any]], rows: list[dict[str, Any]], asks: list[str], combine: str = "all"
) -> dict[str, Any]:
    return {
        "theme": "rebate",
        "as_of": AS_OF,
        "rule": {"combine": combine, "conditions": conditions},
        "sibling": {"of": "purchases", "field": "credits"},
        "rows": rows,
        "asks": [{"qid": QIDS[i], "id": e} for i, e in enumerate(asks)],
        "pattern": "control",
        "big": False,
        "surface": {"seed": 1},
    }


def _num(op: str, value: int, field: str = "purchases") -> dict[str, Any]:
    return {"kind": "number", "field": field, "op": op, "value": value}


def _days_cond(op: str, value: int) -> dict[str, Any]:
    return {"kind": "days", "field": "joined", "op": op, "value": value}


def _cat(op: str, *values: str) -> dict[str, Any]:
    return {"kind": "category", "field": "region", "op": op, "values": list(values)}


def test_margin_of_zero_inclusive_and_strict():
    # Rule: all of purchases >= 2500 and region in {Estrie}.
    # C-14: 2500 >= 2500 holds, Estrie -> true. C-41: 2499 fails -> false.
    # C-114: 2501 holds but region Mauricie fails -> false.
    rows = [_row("C-14", 2500), _row("C-41", 2499), _row("C-114", 2501, region="Mauricie")]
    rows += [_row("C-7", 4000), _row("C-70", 100)]
    world = _world([_num(">=", 2500), _cat("in", "Estrie")], rows, ["C-14", "C-41", "C-114", "C-7", "C-70"])
    assert GENERATOR.solve(world) == {"oak": True, "elm": False, "ash": False, "fir": True, "yew": False}
    # The same rows with a strict "> 2500": C-14 (2500 > 2500) now fails -> false; nothing else moves.
    world["rule"]["conditions"][0] = _num(">", 2500)
    assert GENERATOR.solve(world) == {"oak": False, "elm": False, "ash": False, "fir": True, "yew": False}
    assert "strict_vs_nonstrict" in _fired(world)  # C-14's answer flips under the swapped operator


def test_day_count_boundary_and_same_day():
    # days(2026-03-03) to 2026-06-01: Mar 3 -> Apr 3 = 31, -> May 3 = 30, -> Jun 1 = 29: 90 days.
    # Rule "joined at least 90 days before" (>= 90): C-14 true; C-41 (2026-03-04, 89 days) false.
    # C-114 joined on the review date itself: 0 days, false. C-7 (2025-01-01, 516 days) true.
    # C-77 (2026-03-02, 91 days) true. The second condition (region not in {Gaspésie}) holds for all.
    rows = [
        _row("C-14", joined="2026-03-03"),
        _row("C-41", joined="2026-03-04"),
        _row("C-114", joined=AS_OF),
        _row("C-7"),
        _row("C-77", joined="2026-03-02"),
    ]
    world = _world(
        [_days_cond(">=", 90), _cat("not_in", "Gaspésie")], rows, ["C-14", "C-41", "C-114", "C-7", "C-77"]
    )
    assert _days(world, "2026-03-03") == 90 and _days(world, AS_OF) == 0
    assert GENERATOR.solve(world) == {"oak": True, "elm": False, "ash": False, "fir": True, "yew": True}
    # Strict "more than 90 days": C-14 at exactly 90 now fails.
    world["rule"]["conditions"][0] = _days_cond(">", 90)
    assert GENERATOR.solve(world)["oak"] is False


def test_correction_row_replaces_original_and_lookalike_is_ignored():
    # Rule: all of purchases < 3000 and region in {Estrie, Outaouais}.
    # C-14 original row: 2000 (qualifies); its CORRECTION later in the list: 3200 (fails) -> false.
    # C-41 (look-alike) has 2100 -> true; it must not leak into C-14's answer.
    # C-140: 3000 < 3000 fails -> false. C-5: Outaouais, 10 -> true. C-55: Abitibi -> false.
    rows = [
        _row("C-14", 2000),
        _row("C-41", 2100),
        _row("C-140", 3000),
        _row("C-5", 10, region="Outaouais"),
        _row("C-55", 50, region="Abitibi"),
        _row("C-14", 3200, correction=True),
    ]
    world = _world(
        [_num("<", 3000), _cat("in", "Estrie", "Outaouais")], rows, ["C-14", "C-41", "C-140", "C-5", "C-55"]
    )
    assert GENERATOR.solve(world) == {"oak": False, "elm": True, "ash": False, "fir": True, "yew": False}
    fired = _fired(world)
    assert "duplicate_row_correction" in fired  # the first C-14 row would say true
    assert "lookalike_ids" in fired  # C-41 (true) is a look-alike of C-14 (false)


def test_any_combine_and_column_reader():
    # Rule: any of purchases > 5000, visits <= 12 (third number field).
    # C-14: 4000 fails, visits 12 <= 12 holds -> true. C-41: 6000 holds -> true.
    # C-411: 4000 fails, visits 13 fails -> false; its credits column (7000) would pass "> 5000".
    # C-9: 5000 > 5000 fails, visits 40 fails -> false. C-90: 9000 holds -> true.
    rows = [
        _row("C-14", 4000, visits=12),
        _row("C-41", 6000, visits=50),
        _row("C-411", 4000, visits=13, credits=7000),
        _row("C-9", 5000, visits=40),
        _row("C-90", 9000, visits=40),
    ]
    world = _world(
        [_num(">", 5000), _num("<=", 12, field="visits")],
        rows,
        ["C-14", "C-41", "C-411", "C-9", "C-90"],
        "any",
    )
    assert GENERATOR.solve(world) == {"oak": True, "elm": True, "ash": False, "fir": False, "yew": True}
    assert "column_order" in _fired(world)  # C-411 read from credits would qualify
    world["rule"]["combine"] = "all"
    # All of: C-14 fails 4000 > 5000; C-41 fails visits; C-411 fails; C-9 fails; C-90 fails visits -> all false.
    assert set(GENERATOR.solve(world).values()) == {False}


def test_smallest_world_and_identical_correction_is_a_tie():
    # Five rows, two conditions, one ask. The correction for C-12 repeats the original values
    # exactly (a tie between the two rows), so either reading gives the same answer.
    # Rule: all of purchases <= 1000 and region not_in {Estrie}: C-12 is Mauricie with 1000 -> true.
    rows = [
        _row("C-12", 1000, region="Mauricie"),
        _row("C-21", 1001, region="Mauricie"),
        _row("C-3", 10),
        _row("C-8", 10),
        _row("C-12", 1000, region="Mauricie", correction=True),
    ]
    world = _world([_num("<=", 1000), _cat("not_in", "Estrie")], rows, ["C-12"])
    assert GENERATOR.solve(world) == {"oak": True}
    fired = _fired(world)
    assert "duplicate_row_correction" not in fired
    assert "lookalike_ids" in fired  # C-21 (1001 > 1000) is false
    assert "strict_vs_nonstrict" in fired  # 1000 < 1000 would fail


def test_lookalike_relation():
    assert _lookalike("C-14", "C-41") and _lookalike("C-14", "C-114") and _lookalike("C-14", "C-144")
    assert _lookalike("C-14", "C-141")
    assert (
        not _lookalike("C-14", "C-14") and not _lookalike("C-14", "AC-41") and not _lookalike("C-41", "C-114")
    )


# ---- generated worlds and rendering ---------------------------------------------------------


@cache
def _worlds(n: int = 60) -> list[tuple[dict[str, Any], list[Any]]]:
    out = []
    for index in range(n):
        world = GENERATOR.sample_world(GENERATOR.world_rng(21, index), index)
        out.append((world, GENERATOR.cases_for_world(21, index)))
    return out


@pytest.mark.parametrize("index", range(60))
def test_fair_has_precomputed_facts_and_stress_does_not(index):
    world, cases = _worlds()[index]
    theme = THEMES[world["theme"]]
    by_regime = {c.regime: render(c.request["state"]) for c in cases}
    stress = by_regime["stress"].replace("_", " ")
    ruled = [c for c in world["rule"]["conditions"] if c["kind"] == "number"]
    assert "days since" not in stress
    for cond in ruled:
        assert f"The {theme['numbers'][cond['field']]['label']} figure is the sum" in stress
    if "fair" not in by_regime:
        assert len(world["asks"]) > 10
        return
    fair = by_regime["fair"].replace("_", " ")
    assert "figure is the sum" not in fair
    last = {r["id"]: r for r in world["rows"]}
    for row in last.values():
        for field, label in theme["dates"].items():
            assert f"days since {label}" in fair
            assert str(_days(world, row["dates"][field])) in fair
        for cond in ruled:
            total = row["numbers"][cond["field"]]["total"]
            assert f"{total:,}" in fair


def test_questions_match_across_regimes_and_ids_are_neutral():
    for world, cases in _worlds():
        base = cases[0]
        expected = {a["qid"] for a in world["asks"]}
        for case in cases:
            assert set(case.questions) == expected
            assert case.questions == base.questions
            assert case.meta.control == (not case.meta.traps)
            assert case.meta.traps == base.meta.traps
        for a in world["asks"]:
            assert a["qid"] in QIDS
            assert a["id"] in base.questions[a["qid"]]["instructions"]
        regimes = [c.regime for c in cases]
        assert regimes == (["stress"] if len(world["asks"]) > 10 else ["fair", "stress"])


def test_traps_and_controls_both_occur():
    seen: set[str] = set()
    controls = 0
    for _, cases in _worlds():
        seen.update(cases[0].meta.traps)
        controls += cases[0].meta.control
    assert seen == {"lookalike_ids", "duplicate_row_correction", "strict_vs_nonstrict", "column_order"}
    assert controls >= 15


def test_render_is_deterministic_per_regime():
    world = GENERATOR.sample_world(GENERATOR.world_rng(4, 2), 2)
    a = GENERATOR.render(world, "stress", random.Random("x"))
    b = GENERATOR.render(world, "stress", random.Random("x"))
    assert a.request == b.request
