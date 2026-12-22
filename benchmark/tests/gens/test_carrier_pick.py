"""G08 carrier_pick: hand-worked gold fixtures and rendering checks."""

from __future__ import annotations

import copy
from typing import Any

from s1bench.gens import get_generator
from s1bench.gens.g08_carrier_pick import GENERATOR, analyse, total_price
from s1bench.schema import clef_option_order
from s1bench.tokens import render

STYLE = {"ok": 0, "best": 0, "none": 0, "best_first": False, "none_at": 0}


def quote(
    cid: str,
    base: int,
    fuel: int,
    transit: int,
    hazmat: str = "yes",
    liftgate: str = "yes",
    temp: str = "yes",
) -> dict[str, Any]:
    return {
        "id": cid,
        "name": f"Carrier {cid}",
        "base": base,
        "fuel_pct": 0,
        "fuel": fuel,
        "transit_days": transit,
        "caps": {"hazmat": hazmat, "liftgate": liftgate, "temp": temp},
        "valid_days": 7,
        "extra": "tracking portal included",
    }


def world(
    carriers: list[dict[str, Any]], budget: int = 2000, deadline: int = 5, **needs: bool
) -> dict[str, Any]:
    return {
        "shipment": {
            "ref": "PO-12345",
            "shipper": "Produits Laurentiens",
            "origin": "Laval",
            "destination": "Rimouski",
            "commodity": "boxed hardware fittings",
            "pickup": "2026-10-29",
            "deadline_days": deadline,
            "budget": budget,
            "needs": {"hazmat": False, "liftgate": False, "temp": False, **needs},
        },
        "carriers": carriers,
        "style": STYLE,
    }


def test_smallest_case_cheapest_infeasible_and_on_request():
    # Budget 2000, deadline 5 days, needs hazmat only.
    # lynx  1500+100=1600, 3 days, hazmat on_request -> not confirmed -> ok false (cheapest overall).
    # cabot 1700+136=1836, 4 days, hazmat yes       -> ok true.
    # vigie 1800+150=1950, 2 days, hazmat yes       -> ok true.
    # best = cabot (1836 < 1950); lynx is cheaper but fails, so cheapest_infeasible and
    # available_on_request both fire.
    w = world(
        [
            quote("lynx", 1500, 100, 3, hazmat="on_request"),
            quote("cabot", 1700, 136, 4),
            quote("vigie", 1800, 150, 2),
        ],
        hazmat=True,
    )
    assert GENERATOR.solve(w) == {"ok_lynx": False, "ok_cabot": True, "ok_vigie": True, "best": "cabot"}
    assert analyse(w)["traps"] == {"cheapest_infeasible", "available_on_request"}


def test_exact_budget_and_deadline_day_are_inclusive():
    # Budget 2000, deadline 5, needs liftgate.
    # boreal 1850+150=2000 (margin exactly 0), 5 days (arrives on the deadline day) -> ok true.
    # sterne 1900+120=2020 (20 over), 2 days -> ok false.
    # quartz 1600+100=1700, 6 days (1 day late) -> ok false.
    # best = boreal, the only qualifier; a strict budget reading flips it (budget_boundary).
    w = world(
        [quote("boreal", 1850, 150, 5), quote("sterne", 1900, 120, 2), quote("quartz", 1600, 100, 6)],
        liftgate=True,
    )
    assert GENERATOR.solve(w) == {"ok_boreal": True, "ok_sterne": False, "ok_quartz": False, "best": "boreal"}
    assert "budget_boundary" in analyse(w)["traps"]
    # One dollar more and nothing qualifies.
    w["carriers"][0]["fuel"] = 151
    assert GENERATOR.solve(w)["best"] == "none"


def test_tie_breaks_on_transit_then_id():
    # Budget 3000, deadline 6, needs temp. All three qualify, all at 2500 all-in.
    # zephyr 2300+200, 3 days; alizee 2400+100, 4 days; fjord 2200+300, 3 days.
    # Lowest total ties at 2500; shortest transit 3 days: zephyr and fjord; id first: fjord.
    w = world(
        [quote("zephyr", 2300, 200, 3), quote("alizee", 2400, 100, 4), quote("fjord", 2200, 300, 3)],
        budget=3000,
        deadline=6,
        temp=True,
    )
    assert GENERATOR.solve(w)["best"] == "fjord"
    # Give fjord 4 days: zephyr is now the only 3-day carrier at 2500.
    w["carriers"][2]["transit_days"] = 4
    assert GENERATOR.solve(w)["best"] == "zephyr"


def test_surcharge_changes_ranking_and_unneeded_services_ignored():
    # Budget 2500, deadline 4, needs hazmat. Temperature control is not needed, so "no" there is fine.
    # givre  2000+80=2080,  3 days, temp no -> ok true.
    # nordet 1900+456=2356, 2 days          -> ok true (base cheaper, all-in dearer).
    # ibis   2200+440=2640, 1 day           -> over budget by 140 -> ok false (base 2200 fits).
    # best = givre (2080); by base alone nordet (1900) would win, so the surcharge trap fires.
    w = world(
        [quote("givre", 2000, 80, 3, temp="no"), quote("nordet", 1900, 456, 2), quote("ibis", 2200, 440, 1)],
        budget=2500,
        deadline=4,
        hazmat=True,
    )
    assert GENERATOR.solve(w) == {"ok_givre": True, "ok_nordet": True, "ok_ibis": False, "best": "givre"}
    assert "surcharge_changes_ranking" in analyse(w)["traps"]


def test_none_when_every_quote_fails_for_a_different_reason():
    # Budget 1200, deadline 3, needs hazmat + liftgate + temp.
    # cabot  900+72=972,   2 days, liftgate no          -> false.
    # orignal 1000+80=1080, 4 days (1 day late)          -> false.
    # pluvier 1100+132=1232 (32 over), 1 day             -> false.
    # manitou 800+64=864, 2 days, temp on_request        -> false.
    # best = none.
    w = world(
        [
            quote("cabot", 900, 72, 2, liftgate="no"),
            quote("orignal", 1000, 80, 4),
            quote("pluvier", 1100, 132, 1),
            quote("manitou", 800, 64, 2, temp="on_request"),
        ],
        budget=1200,
        deadline=3,
        hazmat=True,
        liftgate=True,
        temp=True,
    )
    assert GENERATOR.solve(w) == {
        "ok_cabot": False,
        "ok_orignal": False,
        "ok_pluvier": False,
        "ok_manitou": False,
        "best": "none",
    }
    assert "cheapest_infeasible" in analyse(w)["traps"]


def test_solve_does_not_mutate_world():
    w = world([quote("cabot", 900, 72, 2), quote("lynx", 950, 38, 2), quote("ibis", 990, 40, 1)], hazmat=True)
    before = copy.deepcopy(w)
    GENERATOR.solve(w)
    assert w == before


# --------------------------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------------------------

FAIR_ONLY_PHRASES = ("under budget", "over budget", "exactly at budget", "to spare", "all_in_price")


def _worlds(n: int = 60):
    gen = get_generator("carrier_pick")
    for index in range(n):
        yield gen.sample_world(gen.world_rng(21, index), index), gen.cases_for_world(21, index)


def test_registered_and_both_regimes():
    gen = get_generator("G08")
    assert gen is GENERATOR
    cases = gen.cases_for_world(seed=2, index=0)
    assert [c.regime for c in cases] == ["fair", "stress"]
    assert cases[0].meta.category == "G08_carrier_pick"


def test_fair_has_precomputed_facts_and_stress_does_not():
    for w, (fair, stress) in _worlds():
        fair_text, stress_text = render(fair.request["state"]), render(stress.request["state"])
        budget = w["shipment"]["budget"]
        for c in w["carriers"]:
            assert c["id"] in fair_text and c["id"] in stress_text
            total = total_price(c)
            assert f"${total:,}" in fair_text  # the precomputed all-in price
            margin = budget - total
            if margin:
                assert f"${abs(margin):,} {'under' if margin > 0 else 'over'} budget" in fair_text
        assert any(p in fair_text for p in ("to spare", "late"))
        for phrase in FAIR_ONLY_PHRASES:
            assert phrase not in stress_text, (stress.id, phrase)
        assert "fuel" in stress_text  # the surcharge is left to add
        # rules (boundary conventions and the on-request rule) are stated in both regimes
        for text in (fair_text, stress_text):
            assert "on request" in text and "subject to availability" in text


def test_question_ids_and_options_match_documentation():
    for w, (fair, stress) in _worlds():
        assert fair.request["questions"] == stress.request["questions"]
        ids = {c["id"] for c in w["carriers"]}
        assert set(fair.questions) == {f"ok_{i}" for i in ids} | {"best"}
        best = fair.questions["best"]
        assert best["type"] == "choice" and set(best["criteria"]) == ids | {"none"}
        for qid, question in fair.questions.items():
            if qid != "best":
                assert question["type"] == "noul"
            assert len(question["instructions"].split()) <= 25
        for constraint in fair.constraints:
            assert constraint.kind == "implies" and constraint.a.q == "best"


def test_gold_not_always_first_and_controls_present():
    ranks: list[int] = []
    controls = 0
    total = 0
    for _, (fair, stress) in _worlds(120):
        for case in (fair, stress):
            total += 1
            controls += case.meta.control
            assert case.meta.control == (not case.meta.traps)
            if case.meta.control:
                assert "surcharge_changes_ranking" not in case.meta.traps
        assert set(fair.meta.traps) <= set(stress.meta.traps)
        best = fair.questions["best"]
        ranks.append(clef_option_order(best).index(str(fair.gold["best"].answer)))
    assert len(set(ranks)) >= 5
    assert sum(r == 0 for r in ranks) < 0.4 * len(ranks)
    assert controls >= 0.25 * total


def test_explain_is_one_line():
    for w, _ in _worlds(20):
        text = GENERATOR.explain(w)
        assert text and "\n" not in text
