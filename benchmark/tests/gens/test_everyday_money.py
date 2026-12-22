"""G27 everyday_money: hand-worked gold fixtures and rendering checks (spec: specs/families/everyday_money.md)."""

from __future__ import annotations

import copy
import random
from typing import Any

import pytest

from s1bench.gens import get_generator
from s1bench.gens.g27_everyday_money import (
    CHOICE_ID,
    NOUL_ID,
    bulk_cost,
    disc_final,
    fired_traps,
    money,
    split_owed,
    unit_money,
    unit_price,
)
from s1bench.schema import clef_option_order
from s1bench.tokens import render

GEN = get_generator("everyday_money")
STYLE = {"q": 0, "rules": 0, "fair": "prose", "stress": "json", "money": "en", "inv": False}


def world(
    kind: str, questions: list[str], data: dict[str, Any], check: dict[str, Any] | None
) -> dict[str, Any]:
    return {"kind": kind, "questions": questions, "data": data, "check": check, "style": dict(STYLE)}


def pack(oid: str, count: int, size: int, price: int) -> dict[str, Any]:
    return {
        "id": oid,
        "brand": "Vallée Verte",
        "count": count,
        "size_base": size,
        "big_unit": False,
        "price_cents": price,
    }


def unit_data(unit: str, basis: int, options: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "product": "rolled oats",
        "unit": unit,
        "basis": basis,
        "container": "box",
        "store": "Marché Fortin (Lévis)",
        "shopper": "Léa",
        "options": options,
    }


def offer(
    oid: str, list_cents: int, percents: list[int], coupon: int = 0, when: str = "before_tax"
) -> dict[str, Any]:
    return {
        "id": oid,
        "store": f"Store {oid}",
        "list_cents": list_cents,
        "percents": percents,
        "coupon_cents": coupon,
        "coupon_when": when,
    }


def item(name: str, cents: int, who: str) -> dict[str, Any]:
    return {"name": name, "price_cents": cents, "who": who}


def split_data(people: list[str], subject: str, items: list[dict[str, Any]], **tip: Any) -> dict[str, Any]:
    data = {
        "venue": "Bistro Le Fanal (Trois-Rivières)",
        "people": people,
        "subject": subject,
        "items": items,
        "tip_mode": "pre_tax",
        "tip_pct": 18,
        "tip_flat_cents": 0,
        "options": None,
    }
    data.update(tip)
    return data


def store(oid: str, regular: int, deal: tuple[int, int] | None) -> dict[str, Any]:
    return {
        "id": oid,
        "store": f"Épicerie {oid}",
        "regular_cents": regular,
        "deal": None if deal is None else {"k": deal[0], "price_cents": deal[1]},
    }


def bulk_data(qty: int, rule: str, options: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "item": "cans of diced tomatoes",
        "single": "can",
        "qty": qty,
        "rule": rule,
        "shopper": "Noah",
        "options": options,
    }


def threshold(subject: str, measure: str, cmp: str, cents: int) -> dict[str, Any]:
    return {"subject": subject, "measure": measure, "cmp": cmp, "threshold_cents": cents}


# --------------------------------------------------------------------------------------------
# Gold fixtures (each expected gold worked by hand in the comment)
# --------------------------------------------------------------------------------------------

SPLIT_ITEMS = [
    item("tourtière", 2000, "Sam"),
    item("draft beer", 750, "Sam"),
    item("nachos to share", 1600, "shared"),
    item("duck confit", 2500, "Léa"),
    item("espresso", 350, "Noah"),
]

FIXTURES: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    (
        # Tie on unit price: ru = 500 c × 100 / 500 g = 100 c per 100 g; de = 1000 × 100 / 1000 =
        # 100 (tie); fi = 299 × 100 / 250 = 119.6. Tie-break is the smaller pack, so ru (500 g),
        # although "de" sorts first. pair: de (100) < ru (100)? Equal is not cheaper -> false.
        "unit_tie_smaller_pack_wins",
        world(
            "unit_price",
            ["best", "pair"],
            unit_data(
                "g", 100, [pack("de", 1, 1000, 1000), pack("ru", 1, 500, 500), pack("fi", 1, 250, 299)]
            ),
            {"first": "de", "second": "ru"},
        ),
        {"best": "ru", "pair": False},
    ),
    (
        # Multipacks per L: opt1 12 × 355 mL = 4,260 mL at 699 c -> 699,000 / 4,260 = 164.08 c/L;
        # opt2 2,000 mL at 329 -> 164.50; opt3 24 × 355 = 8,520 mL at 1,499 -> 175.94. Best is opt1;
        # the biggest pack (opt3) is the most expensive per litre. pair: opt3 < opt2? No -> false.
        "unit_multipack_biggest_not_cheapest",
        world(
            "unit_price",
            ["best", "pair"],
            unit_data(
                "mL",
                1000,
                [pack("opt3", 24, 355, 1499), pack("opt1", 12, 355, 699), pack("opt2", 1, 2000, 329)],
            ),
            {"first": "opt3", "second": "opt2"},
        ),
        {"best": "opt1", "pair": False},
    ),
    (
        # Discount, margin exactly 0. A: 10,000 - 20% (2,000) = 8,000; - 10% of 8,000 (800) =
        # 7,200; coupon 1,000 before tax -> 6,200; GST 310, QST 6,200 × 9.975% = 618.45 -> 618;
        # final 7,128. B: 9,000 - 30% = 6,300; GST 315, QST 628.425 -> 628; final 7,243.
        # C: 8,000 + 400 + 798 = 9,198, coupon after tax -> 8,698. deal = A.
        # total: A's final 7,128 at most 7,128 -> true (equal counts for "le").
        "discount_stacked_margin_zero",
        world(
            "discount",
            ["deal", "total"],
            {
                "item": "pair of winter boots",
                "buyer": "Chloé",
                "options": [
                    offer("A", 10000, [20, 10], 1000, "before_tax"),
                    offer("B", 9000, [30]),
                    offer("C", 8000, [], 500, "after_tax"),
                ],
            },
            threshold("A", "total", "le", 7128),
        ),
        {"deal": "A", "total": True},
    ),
    (
        # Saving measure: A's full price with tax = 10,000 + 500 + 997.5 -> 998 = 11,498; final
        # 7,128 (above); saving 4,370. "more than 4,370" with equal -> false.
        "discount_saving_equal_is_not_more",
        world(
            "discount",
            ["total"],
            {
                "item": "pair of winter boots",
                "buyer": "Chloé",
                "options": [offer("A", 10000, [20, 10], 1000), offer("B", 9000, [30])],
            },
            threshold("A", "saving", "gt", 4370),
        ),
        {"total": False},
    ),
    (
        # Smallest case, half-cent GST: A: 1,000 + 50 + 99.75 -> 100 = 1,150. B: 1,100 - 10% =
        # 990; GST 49.5 -> 50 (half up); QST 98.7525 -> 99; final 1,139. deal = B.
        "discount_two_offers_half_cent",
        world(
            "discount",
            ["deal"],
            {
                "item": "rain jacket",
                "buyer": "Félix",
                "options": [offer("A", 1000, []), offer("B", 1100, [10])],
            },
            None,
        ),
        {"deal": "B"},
    ),
    (
        # Split, tip on the pre-tax share. Sam: own 2,000 + 750 = 2,750; shared 1,600 / 3 =
        # 533.33; share round(3,283.33) = 3,283. GST 164.15 -> 164; QST 327.48925 -> 327; tip 18%
        # of 3,283 = 590.94 -> 591; owed 4,365 (option P). With the tip on the after-tax 3,774:
        # 679.32 -> 679, total 4,453 (option K, the tip_on_tax bait). owe: 4,365 > 4,400? false.
        "split_pre_tax_tip",
        world(
            "split",
            ["share", "owe"],
            split_data(
                ["Sam", "Léa", "Noah"],
                "Sam",
                copy.deepcopy(SPLIT_ITEMS),
                options=[
                    {"id": "K", "amount_cents": 4453},
                    {"id": "L", "amount_cents": 3774},
                    {"id": "M", "amount_cents": 4038},
                    {"id": "P", "amount_cents": 4365},
                ],
            ),
            threshold("Sam", "total", "gt", 4400),
        ),
        {"share": "P", "owe": False},
    ),
    (
        # Split, tip on the after-tax share, half-cent GST. Zoé: own 1,000 + shared 20 / 2 = 1,010.
        # GST 50.5 -> 51; QST 100.7475 -> 101; after-tax 1,162; tip 15% = 174.3 -> 174; owed
        # 1,336. "less than 1,336" with equal -> false.
        "split_post_tax_equal_is_not_less",
        world(
            "split",
            ["owe"],
            split_data(
                ["Zoé", "Félix"],
                "Zoé",
                [
                    item("trout fillet", 1000, "Zoé"),
                    item("fries basket", 20, "shared"),
                    item("burger", 1900, "Félix"),
                ],
                tip_mode="post_tax",
                tip_pct=15,
            ),
            threshold("Zoé", "total", "lt", 1336),
        ),
        {"owe": False},
    ),
    (
        # Split, flat tip, half-cent share: own 1,000 + 1,001 / 2 = 1,500.5 -> 1,501. GST 75.05 ->
        # 75; QST 149.72475 -> 150; flat tip 500; owed 2,226. "at least 2,226" -> true.
        "split_flat_tip_half_cent_share",
        world(
            "split",
            ["owe"],
            split_data(
                ["Zoé", "Félix"],
                "Zoé",
                [item("pad thai", 1000, "Zoé"), item("bottle of wine", 1001, "shared")],
                tip_mode="flat",
                tip_pct=0,
                tip_flat_cents=500,
            ),
            threshold("Zoé", "total", "ge", 2226),
        ),
        {"owe": True},
    ),
    (
        # Bulk, complete groups only, 7 units. A: 3 for 1,000 -> 2 groups (2,000) + 1 × 349 =
        # 2,349. B: 7 × 329 = 2,303. C: 2 for 600 -> 3 groups (1,800) + 1 × 359 = 2,159. store = C.
        # cost: A's saving = 7 × 349 - 2,349 = 94; more than 100? false.
        "bulk_groups",
        world(
            "bulk",
            ["store", "cost"],
            bulk_data(
                7, "groups", [store("A", 349, (3, 1000)), store("B", 329, None), store("C", 359, (2, 600))]
            ),
            threshold("A", "saving", "gt", 100),
        ),
        {"store": "C", "cost": False},
    ),
    (
        # Same stores, any-quantity rule: A = round(7 × 1,000 / 3 = 2,333.33) = 2,333, saving
        # 2,443 - 2,333 = 110 > 100 -> true. C = 7 × 600 / 2 = 2,100; B 2,303. store = C.
        "bulk_any_quantity",
        world(
            "bulk",
            ["store", "cost"],
            bulk_data(
                7, "any", [store("A", 349, (3, 1000)), store("B", 329, None), store("C", 359, (2, 600))]
            ),
            threshold("A", "saving", "gt", 100),
        ),
        {"store": "C", "cost": True},
    ),
    (
        # Tie: 4 units; ba: 4 × 300 = 1,200; ko: one group of 4 for 1,200 = 1,200. Equal totals go
        # to the id that sorts first -> ba.
        "bulk_tie_first_id",
        world(
            "bulk",
            ["store"],
            bulk_data(4, "groups", [store("ko", 350, (4, 1200)), store("ba", 300, None)]),
            None,
        ),
        {"store": "ba"},
    ),
    (
        # No complete group: 2 units, deal 3 for 900 -> cost 2 × 350 = 700, saving 0. "at least
        # $0.01" -> false.
        "bulk_no_full_group_saving_zero",
        world(
            "bulk",
            ["cost"],
            bulk_data(2, "groups", [store("ko", 350, (3, 900)), store("ba", 380, None)]),
            threshold("ko", "saving", "ge", 1),
        ),
        {"cost": False},
    ),
]


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_gold(name, w, expected):
    assert GEN.solve(copy.deepcopy(w)) == expected


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_renders_both_regimes(name, w, expected):
    questions = []
    for regime in ("fair", "stress"):
        rendered = GEN.render(copy.deepcopy(w), regime, random.Random(0))
        assert set(rendered.request["questions"]) == set(expected)
        assert rendered.control == (not rendered.traps)
        questions.append(rendered.request["questions"])
    assert questions[0] == questions[1]


def test_fixture_traps():
    by_name = {name: w for name, w, _ in FIXTURES}
    assert fired_traps(by_name["unit_multipack_biggest_not_cheapest"], "fair") == [
        "biggest_pack_not_cheapest"
    ]
    # the tie: the naive biggest-pack reader picks de and calls de cheaper than ru
    assert fired_traps(by_name["unit_tie_smaller_pack_wins"], "stress") == ["biggest_pack_not_cheapest"]
    # added percentages (30% off 10,000 = 7,000, coupon -> 6,000 + 300 + 599 = 6,899) still pick A,
    # and 6,899 <= 7,128 keeps "total" true: no flip
    assert fired_traps(by_name["discount_stacked_margin_zero"], "stress") == []
    # the K option is Sam's total with the tip on the after-tax share
    assert fired_traps(by_name["split_pre_tax_tip"], "stress") == ["tip_on_tax"]
    assert fired_traps(by_name["split_pre_tax_tip"], "fair") == ["tip_on_tax"]
    assert fired_traps(by_name["split_flat_tip_half_cent_share"], "stress") == []
    # naive: A at 7 × 1,000 / 3 = 2,333, saving 110 > 100 flips "cost"
    assert fired_traps(by_name["bulk_groups"], "stress") == ["bulk_deal_bait"]
    assert fired_traps(by_name["bulk_groups"], "fair") == []
    assert fired_traps(by_name["bulk_any_quantity"], "stress") == []


# --------------------------------------------------------------------------------------------
# Rendering checks on generated worlds
# --------------------------------------------------------------------------------------------


def _text(state: Any) -> str:
    return state if isinstance(state, str) else render(state)


def _derived(world_: dict[str, Any]) -> list[str]:
    """Money strings that only the fair rendering states (precomputed facts)."""
    kind, data = world_["kind"], world_["data"]
    if kind == "unit_price":
        return [unit_money(unit_price(o, data["basis"])) for o in data["options"]]
    if kind == "discount":
        return [money(disc_final(o)) for o in data["options"]]
    if kind == "split":
        return [money(split_owed(data))]
    return [money(bulk_cost(o, data["qty"], data["rule"])) for o in data["options"]]


def test_renderings_match_spec():
    n = 0
    controls = {"fair": 0, "stress": 0}
    for index in range(160):
        fair, stress = GEN.cases_for_world(seed=21, index=index)
        w = fair.provenance.world
        assert w is not None
        kind = w["kind"]
        assert fair.regime == "fair" and stress.regime == "stress"
        assert fair.questions == stress.questions  # same ids, wording and options
        assert set(fair.questions) <= {CHOICE_ID[kind], NOUL_ID[kind]}
        assert list(fair.questions) == w["questions"]
        if CHOICE_ID[kind] in fair.questions:
            assert set(fair.questions[CHOICE_ID[kind]]["criteria"]) == {o["id"] for o in w["data"]["options"]}
        fair_text, stress_text = _text(fair.request["state"]), _text(stress.request["state"])
        # fair carries the precomputed facts; stress gives raw values only
        assert "precomputed" in fair_text.lower(), fair.id
        assert "precomputed" not in stress_text.lower(), stress.id
        for value in _derived(w):
            assert value in fair_text, (fair.id, value)
        if kind == "split":
            assert money(split_owed(w["data"])) not in stress_text, stress.id
            # stress lists every diner's items; fair only the subject's and the shared ones
            assert all(p in stress_text for p in w["data"]["people"])
        if kind == "discount":
            assert "final price with tax" not in stress_text and "final_with_tax" not in stress_text
        for case in (fair, stress):
            assert case.meta.control == (not case.meta.traps)
            assert f"kind:{kind}" in case.meta.tags
            assert 1 <= case.meta.difficulty <= 5
            controls[case.regime] += case.meta.control
        n += 1
    assert controls["fair"] / n >= 0.25 and controls["stress"] / n >= 0.25


def test_gold_position_and_truth_spread():
    ranks: dict[str, set[str]] = {k: set() for k in CHOICE_ID}
    truth: list[bool] = []
    for index in range(200):
        case = GEN.cases_for_world(seed=4, index=index)[0]
        w = case.provenance.world
        assert w is not None
        kind = w["kind"]
        for qid, gold in case.gold.items():
            if qid == CHOICE_ID[kind]:
                order = clef_option_order(case.questions[qid])
                rank = order.index(str(gold.answer))
                ranks[kind].add("first" if rank == 0 else "last" if rank == len(order) - 1 else "middle")
            else:
                truth.append(bool(gold.answer))
    for kind, seen in ranks.items():
        assert seen == {"first", "middle", "last"}, kind
    assert 0.4 <= sum(truth) / len(truth) <= 0.6
