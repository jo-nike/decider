"""G09 decision_list: hand-worked gold fixtures and rendering checks.

Every fixture shares one record (``_world``): category apparel; flags opened=True, member=False,
receipt=True; order_total 321; case date 2026-05-14, delivered 2026-05-02 (12 days before),
purchased 2026-04-20 (24 days before). The expected gold is derived by hand in each comment.
"""

from __future__ import annotations

import random
from functools import cache
from typing import Any

import pytest

from s1bench.gens.g09_decision_list import GENERATOR, THEMES, _days_since, _fmt_num
from s1bench.tokens import render


def _cat(op: str, *values: str) -> dict[str, Any]:
    return {"kind": "category", "op": op, "values": list(values)}


def _flag(field: str, value: bool) -> dict[str, Any]:
    return {"kind": "flag", "field": field, "value": value}


def _num(op: str, value: int) -> dict[str, Any]:
    return {"kind": "number", "field": "order_total", "op": op, "value": value}


def _days(field: str, op: str, value: int) -> dict[str, Any]:
    return {"kind": "days", "field": field, "op": op, "value": value}


def _r(
    no: int,
    when: list[dict[str, Any]],
    then: str,
    overrides: int | None = None,
    amendment: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {"no": no, "when": when, "then": then, "overrides": overrides, "amendment": amendment}


def _world(rules: list[dict[str, Any]], *, default: str = "deny", ask: int | None = None) -> dict[str, Any]:
    return {
        "theme": "returns",
        "case_date": "2026-05-14",
        "record": {
            "id": "RMA-10001",
            "category": "apparel",
            "flags": {"opened": True, "member": False, "receipt": True},
            "numbers": {"order_total": {"value": 321, "parts": [300, 21]}},
            "dates": {"delivered": "2026-05-02", "purchased": "2026-04-20"},
        },
        "outcomes": ["deny", "exchange", "refund", "store_credit"],
        "default": default,
        "rules": rules,
        "ask_rule": ask,
        "surface": {"seed": 1},
    }


def test_day_count_is_case_date_minus_event():
    world = _world([_r(1, [_flag("member", True)], "refund")] * 3)
    assert _days_since(world, "delivered") == 12  # 2026-05-14 - 2026-05-02
    assert _days_since(world, "purchased") == 24  # 2026-05-14 - 2026-04-20


def test_smallest_list_later_more_specific_rule_loses():
    # Rule 1: member is False -> no match. Rule 2: apparel -> match, exchange.
    # Rule 3 (apparel and opened) also matches and is more specific, but comes later.
    # Gold: exchange; Rule 3 does not decide -> decider False.
    world = _world(
        [
            _r(1, [_flag("member", True)], "refund"),
            _r(2, [_cat("in", "apparel")], "exchange"),
            _r(3, [_cat("in", "apparel"), _flag("opened", True)], "store_credit"),
        ],
        ask=3,
    )
    assert GENERATOR.solve(world) == {"result": "exchange", "decider": False}


def test_margin_of_zero_days_and_amount():
    # days_since(delivered) = 12. Rule 1: 12 < 12 is False. Rule 2: order total 321 > 321 is False.
    # Rule 3: 12 <= 12 is True -> exchange. Rule 4 (321 >= 321, True) is never reached.
    world = _world(
        [
            _r(1, [_days("delivered", "<", 12)], "refund"),
            _r(2, [_num(">", 321)], "store_credit"),
            _r(3, [_days("delivered", "<=", 12)], "exchange"),
            _r(4, [_num(">=", 321)], "refund"),
        ],
        ask=3,
    )
    assert GENERATOR.solve(world) == {"result": "exchange", "decider": True}


def test_amendment_effective_on_case_date_applies():
    # Rule 1 originally matches (opened is True) with deny. Its amendment is effective 2026-05-14,
    # the case date itself, so it is in force: amended condition "opened is False" fails.
    # Rule 2 (apparel) matches -> exchange.
    amendment = {"effective": "2026-05-14", "when": [_flag("opened", False)], "then": "deny"}
    rules = [
        _r(1, [_flag("opened", True)], "deny", amendment=amendment),
        _r(2, [_cat("in", "apparel")], "exchange"),
        _r(3, [_flag("member", True)], "refund"),
    ]
    assert GENERATOR.solve(_world(rules, ask=1)) == {"result": "exchange", "decider": False}
    # One day later (2026-05-15) the amendment is not yet effective: original Rule 1 matches -> deny.
    rules[0]["amendment"] = dict(amendment, effective="2026-05-15")
    assert GENERATOR.solve(_world(rules, ask=1)) == {"result": "deny", "decider": True}


def test_amendment_in_force_changes_the_deciding_outcome():
    # Rule 1's amendment (effective 2026-05-01, before the case date) keeps "apparel" but changes
    # the outcome to store_credit. Rule 1 is the first match -> store_credit.
    amendment = {"effective": "2026-05-01", "when": [_cat("in", "apparel")], "then": "store_credit"}
    rules = [
        _r(1, [_cat("in", "apparel")], "exchange", amendment=amendment),
        _r(2, [_flag("receipt", True)], "refund"),
        _r(3, [_flag("member", True)], "deny"),
    ]
    assert GENERATOR.solve(_world(rules)) == {"result": "store_credit"}


def test_override_jumps_ahead_of_its_target():
    # Evaluation order: [3, 1, 2] (Rule 3 is notwithstanding Rule 1). Rule 3 (apparel) matches
    # -> store_credit, although Rule 1 (receipt True) also matches and is listed first.
    world = _world(
        [
            _r(1, [_flag("receipt", True)], "refund"),
            _r(2, [_num("<", 100)], "deny"),
            _r(3, [_cat("in", "apparel")], "store_credit", overrides=1),
        ],
        ask=3,
    )
    assert GENERATOR.solve(world) == {"result": "store_credit", "decider": True}


def test_override_does_not_beat_an_earlier_rule():
    # Evaluation order: [1, 3, 2]. Rule 1 (apparel) matches first -> exchange. Rule 3 overrides
    # only Rule 2, so it never gets ahead of Rule 1.
    world = _world(
        [
            _r(1, [_cat("in", "apparel")], "exchange"),
            _r(2, [_flag("member", True)], "refund"),
            _r(3, [_flag("opened", True)], "store_credit", overrides=2),
        ],
        ask=3,
    )
    assert GENERATOR.solve(world) == {"result": "exchange", "decider": False}


def test_tie_between_two_overrides_of_one_target():
    # Both Rule 2 and Rule 3 override Rule 1 and both match. Order: [2, 3, 1]: the one listed
    # first goes first -> Rule 2, refund.
    world = _world(
        [
            _r(1, [_cat("in", "apparel")], "exchange"),
            _r(2, [_flag("receipt", True)], "refund", overrides=1),
            _r(3, [_flag("opened", True)], "store_credit", overrides=1),
        ],
        ask=3,
    )
    assert GENERATOR.solve(world) == {"result": "refund", "decider": False}


def test_negated_conditions_and_default():
    # Rule 1 "not opened" fails (opened is True). Rule 2 "neither apparel nor toys" fails.
    # Rule 3: 24 days since purchase > 30 fails. No rule matches -> default store_credit;
    # Rule 1 does not decide -> False.
    world = _world(
        [
            _r(1, [_flag("opened", False)], "refund"),
            _r(2, [_cat("not_in", "apparel", "toys")], "exchange"),
            _r(3, [_days("purchased", ">", 30)], "deny"),
        ],
        default="store_credit",
        ask=1,
    )
    assert GENERATOR.solve(world) == {"result": "store_credit", "decider": False}


def test_negated_condition_that_holds():
    # Rule 1: member False matches "not a member" and "not toys" -> refund.
    world = _world(
        [
            _r(1, [_flag("member", False), _cat("not_in", "toys")], "refund"),
            _r(2, [_cat("in", "apparel")], "exchange"),
            _r(3, [_flag("opened", True)], "deny"),
        ]
    )
    assert GENERATOR.solve(world) == {"result": "refund"}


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
def test_fair_has_precomputed_facts_and_stress_does_not(index):
    world, fair, stress = _pairs()[index]
    theme = THEMES[world["theme"]]
    fair_raw, stress_raw = render(fair.request["state"]), render(stress.request["state"])
    fair_text, stress_text = fair_raw.replace("_", " "), stress_raw.replace("_", " ")  # log keys
    for key in world["record"]["dates"]:
        since = theme["dates"][key][0]
        assert f"days since {since}" in fair_text
        assert str(_days_since(world, key)) in fair_text
    assert "days since" not in stress_text
    for key, num in world["record"]["numbers"].items():
        label, unit = theme["numbers"][key]["label"], theme["numbers"][key]["unit"]
        assert f"{label}" in fair_text and _fmt_num(num["value"], unit) in fair_text
        assert f"together the {label}" in stress_text and f"together the {label}" not in fair_text
    if any(r.get("amendment") for r in world["rules"]):
        assert "In effect for this" in fair_raw or "in_effect" in fair_raw
        assert "In effect for this" not in stress_raw and "in_effect" not in stress_raw


def test_question_ids_and_options_match_across_regimes():
    for world, fair, stress in _pairs():
        assert fair.questions == stress.questions
        expected = {"result", "decider"} if world["ask_rule"] is not None else {"result"}
        assert set(fair.questions) == expected
        assert sorted(fair.questions["result"]["criteria"]) == world["outcomes"]
        assert fair.regime == "fair" and stress.regime == "stress"
        assert fair.meta.control == (not fair.meta.traps)


def test_gold_does_not_always_sort_first():
    ranks = set()
    for _, fair, _ in _pairs():
        order = sorted(fair.questions["result"]["criteria"])
        ranks.add(order.index(fair.gold["result"].answer))
    assert len(ranks) >= 3


def test_render_is_deterministic_per_regime():
    world = GENERATOR.sample_world(GENERATOR.world_rng(4, 2), 2)
    a = GENERATOR.render(world, "stress", random.Random("x"))
    b = GENERATOR.render(world, "stress", random.Random("x"))
    assert a.request == b.request
