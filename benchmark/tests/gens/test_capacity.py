"""G02 capacity: hand-worked gold fixtures and rendering checks (spec: specs/families/capacity.md)."""

from __future__ import annotations

import copy
from typing import Any

from s1bench.gens import get_generator
from s1bench.gens.g02_capacity import GENERATOR, fired_traps, total
from s1bench.schema import clef_option_order
from s1bench.tokens import render

STYLE = {"sep": "comma", "q": 0, "rules": 0, "fair": "prose", "stress": "json"}


def line(
    count: int, per: int, unit: str, tare: int = 0, late: bool = False, kind: str = "pallet"
) -> dict[str, Any]:
    return {
        "label": "maple syrup",
        "kind": kind,
        "count": count,
        "per": per,
        "unit": unit,
        "tare_per": tare,
        "late": late,
    }


def world(dimension: str, lines: list[dict[str, Any]], **fields: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "dimension": dimension,
        "carrier": "Transports Boréal",
        "site": "Quai Saint-Hyacinthe",
        "ref": "L12345",
        "include_tare": False,
        "lines": lines,
        "resource": None,
        "candidates": None,
        "questions": ["over", "band"],
        "style": dict(STYLE),
    }
    base.update(fields)
    return base


def res(amount: int, unit: str) -> dict[str, Any]:
    return {"name": "53-ft dry van T-5317", "amount": amount, "unit": unit}


def cand(cid: str, amount: int, unit: str) -> dict[str, Any]:
    return {"id": cid, "name": f"unit {cid}", "amount": amount, "unit": unit}


# --------------------------------------------------------------------------------------------
# Gold fixtures
# --------------------------------------------------------------------------------------------


def test_margin_of_exactly_zero_and_tare_rule():
    # 10 pallets x 950 kg (tare 25 kg each) = 9,500 kg net; 950 cases x 10 kg = 9,500 kg.
    # Net load 19,000 kg against 19,000 kg: margin exactly 0 -> over false; u = 1 -> band 3.
    # Gross (include_tare): + 10 x 25 = 250 kg -> 19,250 kg > 19,000 -> over true, band 3.
    lines = [line(10, 950, "kg", tare=25), line(950, 10, "kg", kind="case")]
    w = world("weight", lines, resource=res(19000, "kg"))
    assert GENERATOR.solve(w) == {"over": False, "band": 3}
    gross = world("weight", copy.deepcopy(lines), resource=res(19000, "kg"), include_tare=True)
    assert GENERATOR.solve(gross) == {"over": True, "band": 3}
    # the naive reader that flips the tare rule changes `over`, so tare_rule fires in both regimes
    assert fired_traps(w, "fair") == ["tare_rule"] and fired_traps(w, "stress") == ["tare_rule"]


def test_lb_kg_mix_one_pound_decides():
    # Capacity 43,000 lb = 43,000 x 0.45359237 = 19,504.47191 kg.
    # 20 pallets x 950 kg = 19,000 kg, plus one crate:
    #   1,112 lb = 504.39471544 kg -> 19,504.39471544 kg <= 19,504.47191 -> over false;
    #             u = 0.99999604... -> band 2.
    #   1,113 lb = 504.84830781 kg -> 19,504.84830781 kg > 19,504.47191 -> over true, band 3.
    def w(crate_lb: int) -> dict[str, Any]:
        return world(
            "weight", [line(20, 950, "kg"), line(1, crate_lb, "lb", kind="crate")], resource=res(43000, "lb")
        )

    assert GENERATOR.solve(w(1112)) == {"over": False, "band": 2}
    assert GENERATOR.solve(w(1113)) == {"over": True, "band": 3}
    # Face value (lb read as kg): 19,000 + 1,112 = 20,112 "lb" vs 43,000 -> 46.8%, band 0: unit_mix fires.
    assert fired_traps(w(1112), "stress") == ["unit_mix"]
    assert fired_traps(w(1112), "fair") == []


def test_pallet_cases_round_up_and_exactly_full():
    # 3 pallets; 130 cases at 48/pallet -> ceil(2.71) = 3; 96 cases at 48 -> exactly 2; 18 pallets.
    # 3 + 3 + 2 + 18 = 26 positions on a 26-position trailer: exactly full -> over false, band 3.
    lines = [
        line(3, 1, "pallet"),
        line(130, 48, "case", kind="case"),
        line(96, 48, "case", kind="case"),
        line(18, 1, "pallet"),
    ]
    w = world("pallets", lines, resource=res(26, "pallet"))
    assert GENERATOR.solve(w) == {"over": False, "band": 3}
    # one more case on the 96-case line (97 at 48 -> 3 positions) makes 27 > 26
    w["lines"][2]["count"] = 97
    assert GENERATOR.solve(w) == {"over": True, "band": 3}
    # without rounding up: 3 + 2.708 + 2.021 + 18 = 25.73 <= 26 -> not over: unit_mix fires
    assert "unit_mix" in fired_traps(w, "stress")


def test_band_boundaries_are_inclusive_below():
    # Parcels, capacity 200: 2 bags x 25 = 50 parcels + loose parcels.
    def w(loose: int) -> dict[str, Any]:
        lines = [line(2, 25, "parcel", kind="bag"), line(loose, 1, "parcel", kind="loose")]
        return world("parcels", lines, resource=res(200, "parcel"))

    assert GENERATOR.solve(w(49)) == {"over": False, "band": 0}  # 99 / 200 = 49.5%
    assert GENERATOR.solve(w(50)) == {"over": False, "band": 1}  # 100 / 200 = exactly 50%
    assert GENERATOR.solve(w(109)) == {"over": False, "band": 1}  # 159 / 200 = 79.5%
    assert GENERATOR.solve(w(110)) == {"over": False, "band": 2}  # 160 / 200 = exactly 80%
    assert GENERATOR.solve(w(150)) == {"over": False, "band": 3}  # 200 / 200 = exactly 100%
    assert GENERATOR.solve(w(151)) == {"over": True, "band": 3}  # 201 / 200


def test_pick_smallest_fitting_after_conversion():
    # Load: 18 pallets x 1,000 kg = 18,000 kg.
    # orford 40,000 lb = 18,143.6948 kg (fits), beauce 19,500 kg (fits), magog 10,000 lb = 4,535.9 kg
    # (too small), windsor 52,900 lb = 23,995.04 kg (fits). Smallest fitting = orford.
    # By printed number the reader would rank beauce (19,500) below orford (40,000): unit_mix fires.
    w = world(
        "weight",
        [line(18, 1000, "kg")],
        questions=["pick"],
        candidates=[
            cand("orford", 40000, "lb"),
            cand("beauce", 19500, "kg"),
            cand("magog", 10000, "lb"),
            cand("windsor", 52900, "lb"),
        ],
    )
    assert GENERATOR.solve(w) == {"pick": "orford"}
    assert fired_traps(w, "stress") == ["unit_mix"]


def test_pick_tie_breaks_on_sorted_id_and_none():
    # Load 2 lines: 10 totes x 1,000 L + 1 crate 3,000 L = 13,000 L.
    # rimouski 17,000 L and chambly 17,000 L tie on capacity -> the id sorting first: chambly
    # (rimouski is listed first). alma 12,000 L is too small; sorel 33,000 L fits but is larger.
    lines = [line(10, 1000, "L", kind="tote"), line(1, 3000, "L", kind="crate")]
    cands = [
        cand("rimouski", 17000, "L"),
        cand("alma", 12000, "L"),
        cand("chambly", 17000, "L"),
        cand("sorel", 33000, "L"),
    ]
    w = world("volume", lines, questions=["pick"], candidates=cands)
    assert GENERATOR.solve(w) == {"pick": "chambly"}
    # a load of exactly 33,000 L (the smallest feasible case: only sorel, at a margin of 0) and
    # 33,001 L (nothing fits -> none)
    w["lines"][1]["per"] = 23000
    assert GENERATOR.solve(w) == {"pick": "sorel"}
    w["lines"][1]["per"] = 23001
    assert GENERATOR.solve(w) == {"pick": "none"}


def test_ft3_against_m3_and_late_line_counts():
    # 1 crate of 1,165 ft3 = 1,165 x 28.316846592 = 32,989.12628 L, plus 1 carton of 10 L
    # = 32,999.12628 L <= 33,000 L -> over false (u = 0.99997 -> band 2).
    # A late carton of 20 L (instead of 10): 33,009.12628 L > 33,000 -> over true, band 3; leaving the
    # late line out gives 32,989.13 L (not over), so off_by_one_item fires in stress only.
    def w(carton: int, late: bool) -> dict[str, Any]:
        lines = [line(1, 1165, "ft3", kind="crate"), line(1, carton, "L", kind="carton", late=late)]
        return world("volume", lines, resource=res(33000, "L"))

    assert GENERATOR.solve(w(10, False)) == {"over": False, "band": 2}
    late = w(20, True)
    assert GENERATOR.solve(late) == {"over": True, "band": 3}
    assert "off_by_one_item" in fired_traps(late, "stress")
    assert fired_traps(late, "fair") == []


def test_period_thousands_misreading():
    # 3 pallets x 1,200 kg + 40 cases x 25 kg = 4,600 kg on a 4,500 kg truck -> over true.
    # Period-grouped "1.200" and "4.500" read as 1.2 and 4.5: 3.6 + 1,000 = 1,003.6 vs 4.5 -> still
    # over, so the trap does not fire for `over`; with `band` asked the naive band is 3 too
    # (gold 3: 102.2%) -> control-shaped.
    lines = [line(3, 1200, "kg"), line(40, 25, "kg", kind="case")]
    w = world("weight", lines, resource=res(4500, "kg"))
    w["style"]["sep"] = "period"
    assert GENERATOR.solve(w) == {"over": True, "band": 3}
    assert fired_traps(w, "stress") == []
    # Capacity 5,000 kg: gold over false (4,600 <= 5,000, 92% -> band 2); the naive reader compares
    # 1,003.6 with 5.0 and says over: the trap fires.
    w["resource"]["amount"] = 5000
    assert GENERATOR.solve(w) == {"over": False, "band": 2}
    assert fired_traps(w, "stress") == ["thousands_separator"]


def test_solve_does_not_mutate_world():
    w = world("weight", [line(2, 500, "lb", tare=40)], resource=res(4500, "kg"), include_tare=True)
    before = copy.deepcopy(w)
    GENERATOR.solve(w)
    assert w == before


# --------------------------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------------------------

FAIR_ONLY = ("under capacity", "over capacity", "exactly at capacity")


def _worlds(n: int = 80):
    gen = get_generator("capacity")
    for index in range(n):
        yield gen.sample_world(gen.world_rng(21, index), index), gen.cases_for_world(21, index)


def test_registered_and_both_regimes():
    gen = get_generator("G02")
    assert gen is GENERATOR
    cases = gen.cases_for_world(seed=2, index=0)
    assert [c.regime for c in cases] == ["fair", "stress"]
    assert cases[0].meta.category == "G02_capacity"


def test_fair_has_precomputed_facts_and_stress_does_not():
    for w, (fair, stress) in _worlds():
        fair_text, stress_text = render(fair.request["state"]), render(stress.request["state"])
        assert any(p in fair_text for p in FAIR_ONLY), fair.id
        for phrase in FAIR_ONLY:
            assert phrase not in stress_text, (stress.id, phrase)
        assert "%" not in stress_text
        if w["resource"]:
            assert "% of it" in fair_text
        tare = total(w, True) != total(w, False)
        assert ("gross with tare" in fair_text) == tare
        if w["dimension"] == "pallets":
            assert "positions needed" in fair_text.lower()


def test_question_ids_and_options_match_documentation():
    for w, (fair, stress) in _worlds():
        assert fair.request["questions"] == stress.request["questions"]
        assert list(fair.questions) == w["questions"]
        assert w["questions"] in (["over"], ["band"], ["over", "band"], ["pick"])
        for qid, question in fair.questions.items():
            assert len(question["instructions"].split()) <= 25
            if qid == "over":
                assert question["type"] == "noul" and w["resource"]["name"] in question["instructions"]
            elif qid == "band":
                assert question["type"] == "score" and len(question["criteria"]) == 4
            else:
                assert question["type"] == "choice"
                assert set(question["criteria"]) == {c["id"] for c in w["candidates"]} | {"none"}


def test_traps_controls_and_gold_position():
    ranks: list[int] = []
    controls = 0
    n = 0
    for w, cases in _worlds(150):
        for case in cases:
            n += 1
            controls += case.meta.control
            assert case.meta.control == (not case.meta.traps)
            assert case.meta.traps == fired_traps(w, case.regime)
            if case.meta.control:
                assert all(t.startswith("shape:") or t == "exact_boundary" for t in case.meta.tags)
        fair = cases[0]
        for qid, gold in fair.gold.items():
            question = fair.questions[qid]
            if question["type"] == "choice":
                ranks.append(clef_option_order(question).index(str(gold.answer)))
    assert len(set(ranks)) >= 4
    assert sum(r == 0 for r in ranks) < 0.5 * len(ranks)
    assert controls >= 0.25 * n


def test_explain_is_one_line():
    for w, _ in _worlds(20):
        text = GENERATOR.explain(w)
        assert text and "\n" not in text
