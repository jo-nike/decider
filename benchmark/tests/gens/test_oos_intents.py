"""G19 `oos_intents`: hand-worked gold fixtures and rendering checks (spec: specs/families/oos_intents.md)."""

from __future__ import annotations

import copy
import json
import random
from typing import Any

import pytest

from s1bench.canon import dumps_compact
from s1bench.gens import get_generator
from s1bench.gens.g19_oos_intents import _fired
from s1bench.schema import clef_option_order

GEN = get_generator("oos_intents")


def entry(key: str, id_: str | None = None, description: str = "") -> dict[str, Any]:
    return {"key": key, "id": id_ or key, "description": description or f"Handles {key}"}


TELECOM_TEN = [
    entry("activate_sim"),
    entry("cancel_service"),
    entry("change_plan", "plan_change"),
    entry("data_topup"),
    entry("roaming_pass"),
    entry("bill_explain"),
    entry("internet_outage"),
    entry("tech_visit"),
    entry("voicemail_setup"),
    entry("trade_in"),
]


def world(**over: Any) -> dict[str, Any]:
    """A telecom world with the ten intents above; fixtures override the fields that matter."""
    base: dict[str, Any] = {
        "domain": "telecom",
        "org": "Boréal Connect",
        "sister_org": "Caisse du Fjord",
        "qid": "route",
        "q_style": 0,
        "policy_style": 0,
        "customer": "Nadia Ouellet",
        "none_id": "other",
        "none_description": "None of the listed intents covers the request (out of scope)",
        "intents": copy.deepcopy(TELECOM_TEN),
        "extra_intents": [entry("check_balance", "view_balance"), entry("lost_card")],
        "message": {
            "kind": "in_scope",
            "intent": "change_plan",
            "request": "I barely use 2 GB a month. Is there a cheaper plan I can move to?",
            "negation": None,
            "negated": None,
            "negation_first": True,
        },
        "surface_seed": 1234,
    }
    base.update(over)
    return base


def msg(**over: Any) -> dict[str, Any]:
    out = dict(world()["message"])
    out.update(over)
    return out


FIXTURES: list[tuple[str, dict[str, Any], dict[str, Any], list[str] | None]] = [
    (
        # In scope, gold is the alias: message.intent change_plan is offered under the id
        # plan_change -> gold "plan_change" (the id as written, never the key). "plan" is the
        # gold's own keyword, so no trap fires (a shape only).
        "in_scope_alias_id",
        world(),
        {"route": "plan_change"},
        [],
    ),
    (
        # Negation of an offered intent: "I don't want to cancel my service." names cancel_service,
        # which is offered, but the request is a roaming pass -> gold "roaming_pass";
        # negated_intent_word fires (a reader who drops "don't" picks cancel_service).
        "negated_offered_intent",
        world(
            message=msg(
                intent="roaming_pass",
                request="Heading to Mexico for two weeks, I want to use my phone there for data and calls.",
                negation="I don't want to cancel my service.",
                negated="cancel_service",
            )
        ),
        {"route": "roaming_pass"},
        ["negated_intent_word"],
    ),
    (
        # Near-domain out of scope: pause_service is not offered (neither list), its near sibling
        # cancel_service is -> gold is the fallback "other"; near_domain_oos fires. The request
        # contains "hold", a pause_service keyword, but pause_service is not offered, and no
        # offered intent's keyword appears, so keyword_overlap_oos does not fire.
        "near_domain_fallback",
        world(
            message=msg(
                kind="near_oos",
                intent="pause_service",
                request="I'm in Florida from December to April. Can I put my line on hold and restart it when I'm back?",
            )
        ),
        {"route": "other"},
        ["near_domain_oos"],
    ),
    (
        # Smallest catalog (10 intents) with the fallback sorting first: far-domain request
        # (intent null) -> gold "aa_none", which is rank 0 of 11 in Clef's order. "activate" is a
        # keyword of the offered activate_sim -> keyword_overlap_oos fires.
        "smallest_far_keyword_bait_sorts_first",
        world(
            none_id="aa_none",
            message=msg(kind="far_oos", intent=None, request="How do I activate dry yeast for pizza dough?"),
        ),
        {"route": "aa_none"},
        ["keyword_overlap_oos"],
    ),
    (
        # Far-domain control: no keyword of any offered intent (fair) appears -> fallback
        # "zz_other" (last in Clef's order); no trap fires in fair.
        "far_control_sorts_last",
        world(
            none_id="zz_other",
            message=msg(kind="far_oos", intent=None, request="How long do I boil maple sap to get syrup?"),
        ),
        {"route": "zz_other"},
        [],
    ),
    (
        # Rule 1 searches both lists: message.intent lost_card is only in extra_intents (the
        # generator never builds this, but the rule is defined over both) -> gold "lost_card".
        "rule_covers_extra_intents",
        world(
            domain="bank",
            message=msg(
                intent="lost_card",
                request="My credit card was stolen at the gym this morning.",
            ),
        ),
        {"route": "lost_card"},
        None,  # traps not checked: the fair rendering would not offer the gold
    ),
    (
        # Tie between surface cues: the negated intent (data_topup, offered) and the request's
        # keyword "plan" both point at other intents, the request itself is near-domain
        # international_calling (not offered; its sibling roaming_pass is) -> fallback "other";
        # all three traps fire.
        "all_three_traps",
        world(
            message=msg(
                kind="near_oos",
                intent="international_calling",
                request="What would it cost to add unlimited calls to France on my plan?",
                negation="I'm not trying to buy more data.",
                negated="data_topup",
                negation_first=False,
            )
        ),
        {"route": "other"},
        ["keyword_overlap_oos", "negated_intent_word", "near_domain_oos"],
    ),
]


@pytest.mark.parametrize(("label", "w", "expected", "traps"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_gold(label, w, expected, traps):
    assert GEN.solve(copy.deepcopy(w)) == expected
    if traps is not None:
        assert _fired(w, "fair")[0] == traps


def test_fallback_rank_in_fixtures():
    for label, w, expected, _ in FIXTURES:
        if label.endswith("sorts_first") or label.endswith("sorts_last"):
            question = GEN.render(w, "fair", random.Random(0)).request["questions"]["route"]
            order = clef_option_order(question)
            rank = order.index(expected["route"])
            assert rank == (0 if label.endswith("first") else len(order) - 1)


def test_solve_does_not_mutate_world():
    w = world()
    before = json.dumps(w, sort_keys=True)
    GEN.solve(w)
    assert json.dumps(w, sort_keys=True) == before


# --------------------------------------------------------------------------------------------
# Rendering checks on generated worlds
# --------------------------------------------------------------------------------------------


def _state_text(state: Any) -> str:
    return state if isinstance(state, str) else json.dumps(state, ensure_ascii=False)


@pytest.mark.parametrize("index", range(40))
def test_fair_states_precompute_catalog_size_and_isolate_the_request(index):
    w = GEN.sample_world(GEN.world_rng(21, index), index)
    fair, stress = GEN.cases_for_world(21, index)
    n_fair = len(w["intents"])
    n_stress = n_fair + len(w["extra_intents"])
    fair_text, stress_text = _state_text(fair.request["state"]), _state_text(stress.request["state"])
    if isinstance(fair.request["state"], dict):
        assert fair.request["state"]["catalog"]["intents"] == n_fair
    else:
        assert f"{n_fair} intents plus the fallback `{w['none_id']}`" in fair_text
    assert f"{n_stress} intents plus the fallback `{w['none_id']}`" in stress_text
    assert f"({n_fair} intents plus" not in stress_text
    # The rule naming the fallback id is stated in both regimes.
    assert f"`{w['none_id']}`" in fair_text and f"`{w['none_id']}`" in stress_text
    # Fair isolates the request; stress buries it in a transcript with identity-check filler.
    assert w["message"]["request"] in fair_text and w["message"]["request"] in stress_text
    assert "virtual agent" in fair_text or "Routing rule" in fair_text or "| Request |" in fair_text
    assert w["customer"].split()[0] in stress_text and "assistant" in stress_text.lower()


def test_question_ids_and_options_match_documentation():
    for index in range(30):
        w = GEN.sample_world(GEN.world_rng(22, index), index)
        fair, stress = GEN.cases_for_world(22, index)
        assert list(fair.questions) == list(stress.questions) == [w["qid"]]
        fq, sq = fair.questions[w["qid"]], stress.questions[w["qid"]]
        assert fq["type"] == sq["type"] == "choice"
        assert fq["instructions"] == sq["instructions"]
        fair_ids = {e["id"] for e in w["intents"]} | {w["none_id"]}
        assert set(fq["criteria"]) == fair_ids and len(fair_ids) <= 50
        assert set(sq["criteria"]) == fair_ids | {e["id"] for e in w["extra_intents"]}
        assert len(sq["criteria"]) <= 120
        assert fair.gold == stress.gold
        assert w["qid"] in ("route", "intent", "queue", "label", "topic")
        assert w["none_id"] in ("none", "other", "zz_other", "aa_none", "unknown", "out_of_scope")


def test_gold_position_spread_controls_and_trap_rule():
    ranks = {"first": 0, "middle": 0, "last": 0}
    controls = 0
    n = 120
    for index in range(n):
        fair, stress = GEN.cases_for_world(23, index)
        for case in (fair, stress):
            assert case.meta.control == (not case.meta.traps)
            assert set(case.meta.traps) <= {"keyword_overlap_oos", "negated_intent_word", "near_domain_oos"}
        controls += fair.meta.control
        (qid,) = fair.questions
        order = clef_option_order(fair.questions[qid])
        rank = order.index(str(fair.gold[qid].answer))
        ranks["first" if rank == 0 else "last" if rank == len(order) - 1 else "middle"] += 1
    assert ranks["first"] > 0 and ranks["last"] > 0 and ranks["middle"] > n / 2
    assert controls / n >= 0.25


def test_label_mix_in_scope_and_out_of_scope():
    oos = 0
    for index in range(100):
        w = GEN.sample_world(GEN.world_rng(24, index), index)
        oos += GEN.solve(w)[w["qid"]] == w["none_id"]
    assert 0.5 <= oos / 100 <= 0.7


def test_render_is_deterministic_per_regime():
    a = dumps_compact([c.to_json_dict() for c in GEN.cases_for_world(25, 3)])
    b = dumps_compact([c.to_json_dict() for c in GEN.cases_for_world(25, 3)])
    assert a == b


def test_explain_is_one_line():
    for index in range(20):
        w = GEN.sample_world(GEN.world_rng(26, index), index)
        text = GEN.explain(w)
        assert text and "\n" not in text and str(GEN.solve(w)[w["qid"]]) in text
