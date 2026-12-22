"""G23 `probability`: hand-worked gold fixtures and rendering checks (spec: specs/families/probability.md)."""

from __future__ import annotations

import copy
import random
import re
from fractions import Fraction
from typing import Any

import pytest

from s1bench.canon import dumps_compact
from s1bench.gens import get_generator
from s1bench.gens.g23_probability import BP, dec, expected, fired_traps, money, pct_frac, rate
from s1bench.schema import clef_option_order

GEN = get_generator("probability")
COMMON = {"network": "Colis Rive-Nord", "q_style": 0}


def bayes(
    screens: list[dict[str, Any]], question: dict[str, Any], population: int = 10_000
) -> dict[str, Any]:
    return {
        "kind": "bayes",
        "theme": 0,
        "population": population,
        "screens": screens,
        "questions": [question],
        **COMMON,
    }


def rates(groups: list[dict[str, Any]], questions: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "kind": "rates",
        "theme": 0,
        "group_kind": "depot",
        "period": 0,
        "groups": groups,
        "questions": questions,
        **COMMON,
    }


def points(from_bp: int, to_bp: int, questions: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "kind": "points",
        "from_bp": from_bp,
        "to_bp": to_bp,
        "questions": questions,
        "metric": 0,
        "periods": 0,
        "site": "Mirabel",
        **COMMON,
    }


def ev(frame: str, options: list[dict[str, Any]], questions: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "kind": "ev",
        "theme": 0 if frame == "cost" else 3,
        "place": "Lévis",
        "frame": frame,
        "options": options,
        "questions": questions,
        **COMMON,
    }


def screen(key: str, base: int, sens: int, fpr: int) -> dict[str, Any]:
    return {"key": key, "name": key.title(), "base_bp": base, "sens_bp": sens, "fpr_bp": fpr}


def group(key: str, events: int, total: int) -> dict[str, Any]:
    return {"key": key, "name": f"Depot {key}", "events": events, "total": total}


def option(key: str, *outcomes: tuple[int, int]) -> dict[str, Any]:
    return {"key": key, "name": f"Carrier {key}", "outcomes": [{"p_bp": p, "value": v} for p, v in outcomes]}


def pq(qid: str, measure: str, direction: str, thr: int, inclusive: bool) -> dict[str, Any]:
    return {
        "id": qid,
        "type": "noul",
        "measure": measure,
        "direction": direction,
        "threshold_x100": thr,
        "inclusive": inclusive,
    }


FIXTURES: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    (
        # Boundary, posterior exactly 1/2: b = 1%, s = 99%, f = 1%. b*s = 0.0099 and
        # (1-b)*f = 0.99 * 0.01 = 0.0099, so posterior = 0.0099 / 0.0198 = 1/2. "More likely than
        # not" is strict -> false.
        "posterior_exactly_half_strict",
        bayes(
            [screen("granby", 100, 9900, 100)],
            {"id": "odds", "type": "noul", "threshold_bp": 5000, "strict": True},
        ),
        {"odds": False},
    ),
    (
        # Same screen against an inclusive "at least 50%" policy: 1/2 >= 1/2 -> true.
        "posterior_exactly_half_inclusive",
        bayes(
            [screen("granby", 100, 9900, 100)],
            {"id": "odds", "type": "noul", "threshold_bp": 5000, "strict": False},
        ),
        {"odds": True},
    ),
    (
        # Classic base-rate case: per 10,000 parcels, 10 fraudulent, 9.9 of them flagged (99%);
        # 9,990 legitimate, 199.8 flagged (2%). Posterior = 9.9 / 209.7 = 0.0472 < 20% -> false,
        # though the 99% sensitivity clears 20% (base_rate_neglect fires).
        "rare_condition_sensitive_test",
        bayes(
            [screen("laval", 10, 9900, 200)],
            {"id": "odds", "type": "noul", "threshold_bp": 2000, "strict": False},
        ),
        {"odds": False},
    ),
    (
        # Two sites. Sherbrooke: b 15%, s 75%, f 8%: 0.1125 / (0.1125 + 0.85 * 0.08 = 0.068) =
        # 0.1125 / 0.1805 = 0.623. Granby: b 0.2%, s 98%, f 8%: 0.00196 / (0.00196 + 0.07984) =
        # 0.024. Gold sherbrooke, although Granby's scanner is more sensitive.
        "two_sites_compare",
        bayes(
            [screen("granby", 20, 9800, 800), screen("sherbrooke", 1500, 7500, 800)],
            {"id": "site", "type": "choice"},
        ),
        {"site": "sherbrooke"},
    ),
    (
        # Tie for the highest rate: X 5/200 = 2.5% and Y 25/1000 = 2.5%, Z 10/1000 = 1%. Tie-break:
        # the key that sorts first -> "X". compare X vs Y: equal rates are not "higher" -> false.
        "rate_tie",
        rates(
            [group("Y", 25, 1000), group("X", 5, 200), group("Z", 10, 1000)],
            [
                {"id": "rate", "type": "choice", "goal": "highest"},
                {"id": "compare", "type": "noul", "a": "X", "b": "Y"},
            ],
        ),
        {"rate": "X", "compare": False},
    ),
    (
        # Smallest world: two depots. A 523/12,500 = 4.184%, B 253/5,000 = 5.06%. Lowest -> A
        # (more events, lower rate). compare B vs A: 5.06% > 4.184% -> true (counts say false).
        "two_groups_lowest",
        rates(
            [group("a", 523, 12500), group("b", 253, 5000)],
            [
                {"id": "rate", "type": "choice", "goal": "lowest"},
                {"id": "compare", "type": "noul", "a": "b", "b": "a"},
            ],
        ),
        {"rate": "a", "compare": True},
    ),
    (
        # 40% -> 46%: +600 hundredths of a point (6 points), relative 600 * 10000 / 4000 = 1500
        # (15%). shift: "more than 6 percentage points" -> 6 > 6 false (margin exactly 0).
        # growth: "at least 15%" -> 15 >= 15 true.
        "points_boundaries",
        points(4000, 4600, [pq("shift", "pp", "up", 600, False), pq("growth", "pct", "up", 1500, True)]),
        {"shift": False, "growth": True},
    ),
    (
        # 50% -> 45%: -5 points, relative -500 * 10000 / 5000 = -1000 (-10%). shift: "fall by more
        # than 5%" -> 10 > 5 true (points reader: 5 > 5 false). growth: "fall by at least 8
        # percentage points" -> 5 >= 8 false.
        "points_fall",
        points(5000, 4500, [pq("shift", "pct", "down", 500, False), pq("growth", "pp", "down", 800, True)]),
        {"shift": True, "growth": False},
    ),
    (
        # A "rise" question on a value that fell: v = -500 < 100 -> false.
        "points_wrong_direction",
        points(5000, 4500, [pq("shift", "pp", "up", 100, False)]),
        {"shift": False},
    ),
    (
        # Costs. K: 45% x 1,470 + 55% x 2,850 = 661.50 + 1,567.50 = 2,229. N: 80% x 1,550 + 20% x
        # 2,410 = 1,240 + 482 = 1,722. pick N (K has the cheapest single outcome, 1,470).
        # edge N vs K: 1,722 < 2,229 -> true.
        "ev_cost",
        ev(
            "cost",
            [option("K", (4500, 1470), (5500, 2850)), option("N", (8000, 1550), (2000, 2410))],
            [{"id": "pick", "type": "choice"}, {"id": "edge", "type": "noul", "a": "N", "b": "K"}],
        ),
        {"pick": "N", "edge": True},
    ),
    (
        # Tie in expected value: A 100% x 1,000 = 1,000; B 50% x 2,000 + 50% x 0 = 1,000. edge A vs B
        # is strict -> false; pick ties go to the key that sorts first -> "A".
        "ev_tie",
        ev(
            "gain",
            [option("B", (5000, 2000), (5000, 0)), option("A", (10000, 1000))],
            [{"id": "edge", "type": "noul", "a": "A", "b": "B"}, {"id": "pick", "type": "choice"}],
        ),
        {"edge": False, "pick": "A"},
    ),
]


@pytest.mark.parametrize(("name", "w", "expected_gold"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_gold(name, w, expected_gold):
    assert GEN.solve(copy.deepcopy(w)) == expected_gold


@pytest.mark.parametrize(("name", "w", "expected_gold"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_renders_both_regimes(name, w, expected_gold):
    fair = GEN.render(w, "fair", random.Random(0))
    stress = GEN.render(w, "stress", random.Random(0))
    assert set(fair.request["questions"]) == set(expected_gold)
    assert fair.request["questions"] == stress.request["questions"]


def test_fixture_traps():
    by_name = {name: w for name, w, _ in FIXTURES}
    assert fired_traps(by_name["rare_condition_sensitive_test"]) == ["base_rate_neglect"]
    assert fired_traps(by_name["posterior_exactly_half_inclusive"]) == []
    assert fired_traps(by_name["two_sites_compare"]) == ["base_rate_neglect"]
    assert fired_traps(by_name["two_groups_lowest"]) == ["relative_vs_absolute"]
    assert fired_traps(by_name["points_fall"]) == ["percent_vs_points"]
    assert fired_traps(by_name["ev_cost"]) == ["headline_payoff"]


def test_formatting_helpers():
    assert dec(Fraction(1997, 10)) == "199.7"
    assert dec(1_000_000) == "1,000,000"
    assert money(Fraction(3, 2)) == "$1.50"
    assert pct_frac(Fraction(7, 3200)) == "0.21875%"


def _text(state: Any) -> str:
    return state if isinstance(state, str) else dumps_compact(state)


EXPECTED_IDS = {
    "bayes": [{"odds"}, {"site"}],
    "rates": [{"rate"}, {"compare"}, {"rate", "compare"}],
    "points": [{"shift"}, {"shift", "growth"}],
    "ev": [{"pick"}, {"edge"}, {"pick", "edge"}],
}
CENTS = re.compile(r"\$[\d,]+\.\d\d")


def test_renderings_match_spec():
    controls = {"fair": 0, "stress": 0}
    n = 0
    for index in range(160):
        fair, stress = GEN.cases_for_world(seed=21, index=index)
        w = fair.provenance.world
        assert w is not None
        assert fair.regime == "fair" and stress.regime == "stress"
        assert set(fair.questions) in EXPECTED_IDS[w["kind"]]
        assert fair.questions == stress.questions  # same ids, wording, options
        for q in fair.questions.values():
            if q["type"] == "choice":
                assert list(q["criteria"]) == sorted(q["criteria"])
        ftext, stext = _text(fair.request["state"]), _text(stress.request["state"])
        if w["kind"] == "bayes":
            # fair: natural frequencies with the flagged total; stress: raw rates only
            n_pop = w["population"]
            for s in w["screens"]:
                bad = Fraction(n_pop * s["base_bp"], BP)
                flagged = bad * Fraction(s["sens_bp"], BP) + (n_pop - bad) * Fraction(s["fpr_bp"], BP)
                assert dec(flagged) in ftext, fair.id
            assert "flagged among them" in ftext or "are flagged" in ftext
            assert "are flagged" not in stext and "flagged among them" not in stext
        elif w["kind"] == "rates":
            for g in w["groups"]:
                assert pct_frac(rate(g)) in ftext, fair.id
            assert "%" not in stext, stress.id
        elif w["kind"] == "points":
            assert "percentage points" in ftext and "a relative" in ftext
            assert "a relative increase" not in stext and "a relative decrease" not in stext
            assert re.search(r"(up|down) [\d.]+ percentage points", stext) is None
        else:
            for o in w["options"]:
                assert money(expected(o)) in ftext, fair.id
            assert not CENTS.search(stext), stress.id
        for case in (fair, stress):
            controls[case.regime] += case.meta.control
            assert case.meta.control == (not case.meta.traps)
            assert 1 <= case.meta.difficulty <= 5
        assert fair.meta.traps == stress.meta.traps
        n += 1
    assert controls["fair"] / n >= 0.25 and controls["stress"] / n >= 0.25


def test_gold_rank_spread():
    ranks: dict[int, set[int]] = {2: set(), 3: set(), 4: set()}
    for index in range(400):
        case = GEN.cases_for_world(seed=4, index=index)[0]
        for qid, question in case.questions.items():
            if question["type"] == "choice":
                order = clef_option_order(question)
                ranks[len(order)].add(order.index(str(case.gold[qid].answer)))
    assert ranks[2] == {0, 1} and ranks[3] == {0, 1, 2} and ranks[4] == {0, 1, 2, 3}


def test_every_kind_and_trap_appears():
    kinds, traps = set(), set()
    for index in range(80):
        case = GEN.cases_for_world(seed=8, index=index)[0]
        assert case.provenance.world is not None
        kinds.add(case.provenance.world["kind"])
        traps.update(case.meta.traps)
    assert kinds == {"bayes", "rates", "points", "ev"}
    assert traps == {"base_rate_neglect", "relative_vs_absolute", "percent_vs_points", "headline_payoff"}
