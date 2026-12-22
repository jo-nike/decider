"""G25 `gsm_isomorph`: hand-worked gold fixtures and rendering checks (spec: specs/families/gsm_isomorph.md)."""

from __future__ import annotations

import copy
import random
import re
from collections import Counter
from typing import Any

import pytest

from s1bench.gens import get_generator
from s1bench.gens.g25_gsm_isomorph import INSTRUCTIONS, distractors, fired_traps, steps
from s1bench.schema import clef_option_order

GEN = get_generator("gsm_isomorph")


def world(kind: str, params: dict[str, Any], options: dict[str, int], theme: int = 0) -> dict[str, Any]:
    return {
        "kind": kind,
        "params": params,
        "surface": {
            "theme": theme,
            "names": ["Rosalie", "Félix", "Justine", "Mathis", "Noémie"],
            "place": "Rimouski",
            "shop": "Comptoir du Coteau",
        },
        "n_options": len(options),
        "options": options,
    }


FIXTURES: list[tuple[str, dict[str, Any], str]] = [
    (
        # Rate with a break and a set-aside fraction: 5 h x 60 - 30 min = 270 min running;
        # 18 every 4 minutes -> 18 x 270 / 4 = 1215 made; a third set aside -> 1215 x 2/3 = 810 -> C.
        # unit_rate reads 18 per minute (18 x 270 x 2/3 = 3240); multi_step stops at 1215.
        "rate_break_share",
        world(
            "rate",
            {"amount": 18, "per": 4, "hours": 5, "brk": 30, "share": [1, 3], "other": 0},
            {"A": 805, "B": 1620, "C": 810, "D": 812},
        ),
        "C",
    ),
    (
        # Rate control: 3 h x 60 - 20 = 160 min at 12 per minute -> 1920 -> A. No reader applies.
        "rate_control",
        world(
            "rate",
            {"amount": 12, "per": 1, "hours": 3, "brk": 20, "share": [0, 1], "other": 0},
            {"A": 1920, "B": 1922, "C": 960, "D": 1910},
        ),
        "A",
    ),
    (
        # Stacked discounts then change: 2 x 35 + 50 = 120; 20% off -> 96; a further 25% off the
        # reduced total -> 72; paid 100 -> 28 change -> B. Adding the percentages (45% off) gives
        # 66 and change 34; stopping before the change gives 72.
        "discount_stacked_change",
        world(
            "discount",
            {"items": [[2, 35], [1, 50]], "d1": 20, "d2": 25, "paid": 100, "other": 0, "item_ids": [3, 8]},
            {"A": 34, "B": 28, "C": 56, "D": 30},
            theme=1,
        ),
        "B",
    ),
    (
        # Distractor item: 3 x 12 + 64 = 100 at 25% off -> 75 -> D. Counting the $20 item that was
        # put back gives 120 x 0.75 = 90.
        "discount_irrelevant_item",
        world(
            "discount",
            {"items": [[3, 12], [1, 64]], "d1": 25, "d2": 0, "paid": 0, "other": 20, "item_ids": [0, 8]},
            {"A": 76, "B": 73, "C": 150, "D": 75},
            theme=1,
        ),
        "D",
    ),
    (
        # Ages from an anchor, a sum and the past: parent 40 now, 31 at birth -> A is 9; B = 3 x 9 =
        # 27; C = 27 - 4 = 23; five years ago B + C = 22 + 18 = 40 -> C. multi_step gives 50 (now).
        "ages_anchor_sum_past",
        world(
            "ages",
            {"a": 9, "mult": 3, "gap": -4, "years": -5, "ask": "sum", "anchor": 40, "other": 0},
            {"A": 45, "B": 50, "C": 40, "D": 38},
        ),
        "C",
    ),
    (
        # Ages with a distractor age, ten options: B = 2 x 6 = 12, C = 15, in 4 years 19 -> J.
        # multi_step gives 15; reading the neighbour's 30 as A gives 60 + 3 + 4 = 67.
        "ages_irrelevant_ten",
        world(
            "ages",
            {"a": 6, "mult": 2, "gap": 3, "years": 4, "ask": "c", "anchor": 0, "other": 30},
            {"A": 20, "B": 18, "C": 21, "D": 17, "E": 24, "F": 14, "G": 29, "H": 9, "I": 38, "J": 19},
        ),
        "J",
    ),
    (
        # Work with a half rate and a remainder: 4 workers make 30 in 3 h -> 30 / 12 = 2.5 per
        # worker-hour; 6 workers -> 15 per hour; 120 - 45 = 75 left -> 75 / 15 = 5 hours -> A.
        # unit_rate takes 30 / 3 = 10 per worker (75 / 60 = 1.25); multi_step ignores the 45 (8).
        "work_half_rate_remaining",
        world(
            "work",
            {"crew": 4, "hours": 3, "tasks": 30, "new_crew": 6, "target": 120, "done": 45, "other": 0},
            {"A": 5, "B": 8, "C": 10, "D": 6},
        ),
        "A",
    ),
    (
        # Work control: one worker, 32 in 4 h -> 8 per hour; 2 workers -> 16 per hour; 160 / 16 = 10 -> D.
        "work_control",
        world(
            "work",
            {"crew": 1, "hours": 4, "tasks": 32, "new_crew": 2, "target": 160, "done": 0, "other": 0},
            {"A": 9, "B": 20, "C": 12, "D": 10},
        ),
        "D",
    ),
    (
        # Mixture, the complement of a nested percentage: 8 x 40 = 320; 25% -> 80; 30% of those ->
        # 24; not route 7 riders -> 320 - 24 = 296 -> B. Applying 30% to the whole gives
        # 320 - 96 = 224; stopping before the subtraction gives 24.
        "mixture_rest_nested",
        world(
            "mixture",
            {"rows": 8, "per_row": 40, "pct": 25, "sub_pct": 30, "ask": "rest", "other": 0},
            {"A": 294, "B": 296, "C": 24, "D": 592},
        ),
        "B",
    ),
    (
        # Mixture with a distractor count: 1200 x 25% = 300; 40% of those = 120 -> B. Applying 40%
        # to the whole gives 480; stopping at the part gives 300; using the other 900 gives 90.
        "mixture_irrelevant_count",
        world(
            "mixture",
            {"rows": 1, "per_row": 1200, "pct": 25, "sub_pct": 40, "ask": "sub", "other": 900},
            {"A": 60, "B": 120, "C": 1200, "D": 118},
        ),
        "B",
    ),
    (
        # Savings: 15 $/h x 8 h x 50% = 60 a week; 150 + 90 = 240, minus 60 saved = 180 -> 3 weeks -> B.
        # multi_step ignores the 60 saved (4); unit_rate reads $15 as the weekly pay (180 / 7.5 = 24).
        "savings_hourly_keep",
        world(
            "savings",
            {"wage": 15, "hours": 8, "keep": 50, "prices": [150, 90], "saved": 60, "other": 0},
            {"A": 4, "B": 3, "C": 30, "D": 5},
        ),
        "B",
    ),
    (
        # Savings control: $40 a week, 75% kept -> 30 a week; 210 / 30 = 7 -> A.
        "savings_control",
        world(
            "savings",
            {"wage": 40, "hours": 1, "keep": 75, "prices": [210], "saved": 0, "other": 0},
            {"A": 7, "B": 8, "C": 70, "D": 6},
        ),
        "A",
    ),
]
BY_NAME = {name: w for name, w, _ in FIXTURES}


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_gold(name, w, expected):
    assert GEN.solve(copy.deepcopy(w)) == {"answer": expected}


def test_fixture_traps():
    expected = {
        "rate_break_share": ["multi_step", "unit_rate"],
        "rate_control": [],
        "discount_stacked_change": ["multi_step", "percent_of_percent"],
        "discount_irrelevant_item": ["irrelevant_detail"],
        "ages_anchor_sum_past": ["multi_step"],
        "ages_irrelevant_ten": ["multi_step", "irrelevant_detail"],
        "work_half_rate_remaining": ["multi_step", "unit_rate"],
        "work_control": [],
        "mixture_rest_nested": ["multi_step", "percent_of_percent"],
        "mixture_irrelevant_count": ["multi_step", "percent_of_percent", "irrelevant_detail"],
        "savings_hourly_keep": ["multi_step", "unit_rate"],
        "savings_control": [],
    }
    assert {name: fired_traps(w) for name, w in BY_NAME.items()} == expected


def test_fixture_steps():
    got = {name: steps(w) for name, w in BY_NAME.items()}
    assert got == {
        "rate_break_share": 6,
        "rate_control": 3,
        "discount_stacked_change": 5,
        "discount_irrelevant_item": 3,
        "ages_anchor_sum_past": 6,
        "ages_irrelevant_ten": 3,
        "work_half_rate_remaining": 5,
        "work_control": 3,
        "mixture_rest_nested": 4,
        "mixture_irrelevant_count": 2,
        "savings_hourly_keep": 5,
        "savings_control": 2,
    }


def test_solve_needs_exactly_one_matching_option():
    w = copy.deepcopy(BY_NAME["rate_break_share"])
    w["options"]["D"] = 810
    with pytest.raises(ValueError):
        GEN.solve(w)


def test_distractor_recipe_dedupes_and_pads():
    # gold 10: 11, 9, 12, 8, 15, 5, 20, (0 dropped), (20 dup), 100, (5 dup) -> 8; padded with 13
    assert sorted(distractors(10, 9, random.Random(0))) == sorted([11, 9, 12, 8, 15, 5, 20, 100, 13])
    # gold 1 (odd, small): 2, 3, 6, 11, 10, then nearby 4, 5, 7, 8
    assert sorted(distractors(1, 9, random.Random(0))) == [2, 3, 4, 5, 6, 7, 8, 10, 11]
    # 4-choice picks 3 distinct recipe values
    picked = distractors(144, 3, random.Random(1))
    assert len(set(picked)) == 3 and set(picked) <= {145, 143, 146, 142, 149, 139, 154, 134, 288, 1440, 72}


def _text(state: Any) -> str:
    """The problem text of a state: the string (prose, email, table), the JSON `problem` or all messages."""
    if isinstance(state, dict):
        return state["problem"]
    if isinstance(state, list):
        return " ".join(m["text"] for m in state)
    return state


def _numbers(text: str) -> set[int]:
    return {int(x) for x in re.findall(r"(?<![\d/])\d+(?![\d/])", text)}


def test_stress_states_hold_raw_values_only():
    for seed in range(20):
        rng = random.Random(seed)
        rate = _text(GEN.render(BY_NAME["rate_break_share"], "stress", rng).request["state"])
        assert "18" in rate and "4 minutes" in rate
        assert "30" in rate
        assert not _numbers(rate) & {270, 1215, 810, 405}  # running time, made, kept, set aside
        disc = _text(GEN.render(BY_NAME["discount_stacked_change"], "stress", rng).request["state"])
        assert "$35" in disc and "20%" in disc and "25%" in disc and "$100" in disc
        assert not _numbers(disc) & {120, 96, 72, 28}
        mix = _text(GEN.render(BY_NAME["mixture_rest_nested"], "stress", rng).request["state"])
        assert "8 classes of 40 students" in mix
        assert not _numbers(mix) & {320, 80, 24, 296}
        sav = _text(GEN.render(BY_NAME["savings_hourly_keep"], "stress", rng).request["state"])
        assert "$15" in sav and "8 hours" in sav and "$60" in sav
        assert not _numbers(sav) & {120, 240, 180, 3}
        age = _text(GEN.render(BY_NAME["ages_anchor_sum_past"], "stress", rng).request["state"])
        assert "40" in age and "31" in age and "5 years ago" in age
        assert not _numbers(age) & {9, 27, 23}


def test_distractors_are_rendered_for_another_entity():
    for seed in range(20):
        rng = random.Random(seed)
        disc = _text(GEN.render(BY_NAME["discount_irrelevant_item"], "stress", rng).request["state"])
        assert "$20" in disc and ("put" in disc or "not" in disc)
        mix = _text(GEN.render(BY_NAME["mixture_irrelevant_count"], "stress", rng).request["state"])
        assert "high school across the street has 900 students" in mix
        age = _text(GEN.render(BY_NAME["ages_irrelevant_ten"], "stress", rng).request["state"])
        assert "Mathis" in age and "30" in age


def test_renderings_match_spec():
    controls = 0
    n = 0
    ranks: dict[int, Counter[int]] = {4: Counter(), 10: Counter()}
    formats: Counter[str] = Counter()
    step_counts: Counter[int] = Counter()
    for index in range(240):
        cases = GEN.cases_for_world(seed=21, index=index)
        assert [c.regime for c in cases] == ["stress"]
        case = cases[0]
        w = case.provenance.world
        assert w is not None
        k = 4 if index % 2 == 0 else 10
        assert w["n_options"] == k
        assert set(case.questions) == {"answer"}
        q = case.questions["answer"]
        assert q["type"] == "choice" and q["instructions"] == INSTRUCTIONS
        assert list(clef_option_order(q)) == list("ABCDEFGHIJ"[:k])
        values = [int(v) for v in q["criteria"].values()]
        assert len(set(values)) == k and min(values) >= 1
        gold = str(case.gold["answer"].answer)
        ranks[k][clef_option_order(q).index(gold)] += 1
        assert "isomorph:gsm8k" in case.meta.tags
        assert case.meta.traps == fired_traps(w)
        assert case.meta.control == (not case.meta.traps)
        if case.meta.control:
            assert any(t.startswith("shape:") for t in case.meta.tags)
            assert w["params"]["other"] == 0  # controls carry no distractor number
        assert 1 <= case.meta.difficulty <= 5
        step_counts[steps(w)] += 1
        formats[case.meta.format] += 1
        controls += case.meta.control
        n += 1
    assert controls / n >= 0.25
    assert set(ranks[4]) == set(range(4)) and max(ranks[4].values()) == min(ranks[4].values())
    assert set(ranks[10]) == set(range(10)) and max(ranks[10].values()) == min(ranks[10].values())
    assert set(step_counts) <= set(range(2, 9))
    assert sum(step_counts[s] for s in (3, 4, 5)) / n >= 0.6  # most problems take 3-5 steps
    assert set(formats) == {"prose", "json", "email", "messages", "table"}
