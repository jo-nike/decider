"""G22 `logic`: hand-worked gold fixtures and rendering checks (spec: specs/families/logic.md)."""

from __future__ import annotations

import itertools
import random
from functools import cache
from typing import Any

import pytest

from s1bench.gens import get_generator
from s1bench.gens.g22_logic import _entail_answer, _entail_fired, _premise_set
from s1bench.tokens import render

GEN = get_generator("logic")


def _s(form: str, a: str, b: str) -> dict[str, Any]:
    return {"form": form, "a": a, "b": b}


def _cat(premises: list[Any], claim: Any) -> dict[str, Any]:
    return {"kind": "syllogism", "system": "categorical", "premises": premises, "claim": claim, "q_style": 0}


def _prop(premises: list[Any], claim: Any) -> dict[str, Any]:
    return {
        "kind": "propositional",
        "system": "propositional",
        "premises": premises,
        "claim": claim,
        "q_style": 0,
    }


# ---- syllogisms ---------------------------------------------------------------------------


def test_barbara_is_valid():
    # All S are M, All M are P: every S is an M and every M a P, so every S is a P -> true.
    assert GEN.solve(_cat([_s("all", "S", "M"), _s("all", "M", "P")], _s("all", "S", "P"))) == {
        "follows": True
    }


def test_undistributed_middle_is_invalid_and_baits_conversion():
    # All P are M, All S are M: S and P can be disjoint parts of M -> "All S are P" fails -> false.
    # The conversion reader adds "All M are P" and gets S in M in P -> true, so the trap fires.
    world = _cat([_s("all", "P", "M"), _s("all", "S", "M")], _s("all", "S", "P"))
    assert GEN.solve(world) == {"follows": False}
    world.update(chains=[], distractors=[], vocab={})
    fired, _ = _entail_fired(world, "fair", False)
    assert fired == ["illicit_conversion"]


def test_non_empty_groups_make_existential_conclusions_follow():
    # Boundary of the "every named group is non-empty" rule: All S are M, All M are P. S has a
    # member, that member is an M and so a P -> "Some S are P" -> true.
    world = _cat([_s("all", "S", "M"), _s("all", "M", "P")], _s("some", "S", "P"))
    assert GEN.solve(world) == {"follows": True}
    # Some S are M, Some M are P: the M that are S may not be the M that are P -> false;
    # reading "some" as "all" makes it Barbara -> the some_vs_all trap fires.
    world = _cat([_s("some", "S", "M"), _s("some", "M", "P")], _s("some", "S", "P"))
    assert GEN.solve(world) == {"follows": False}
    world.update(chains=[], distractors=[], vocab={})
    assert "some_vs_all" in _entail_fired(world, "fair", False)[0]


def test_no_premise_and_some_not():
    # No M are P, Some S are M: those S are M, hence not P -> "Some S are not P" -> true.
    # "No S are P" does not follow: other S may be P -> false.
    premises = [_s("no", "M", "P"), _s("some", "S", "M")]
    assert GEN.solve(_cat(premises, _s("some_not", "S", "P"))) == {"follows": True}
    assert GEN.solve(_cat(premises, _s("no", "S", "P"))) == {"follows": False}


# ---- propositional ------------------------------------------------------------------------


def test_modus_ponens_and_affirming_the_consequent():
    # p -> q, p: q true in the only model -> true.  p -> q, q: the model p=F, q=T breaks "p" -> false.
    assert GEN.solve(_prop([["imp", "p", "q"], "p"], "q")) == {"follows": True}
    world = _prop([["imp", "p", "q"], "q"], "p")
    assert GEN.solve(world) == {"follows": False}
    world.update(chains=[], distractors=[], vocab={})
    assert _entail_fired(world, "fair", False)[0] == ["affirming_the_consequent"]


def test_disjunctive_syllogism_and_inclusive_or():
    # p or q, not p: q is forced -> true.  p or q, p: q may be either (or is inclusive) -> "not q" false.
    assert GEN.solve(_prop([["or", "p", "q"], ["not", "p"]], "q")) == {"follows": True}
    assert GEN.solve(_prop([["or", "p", "q"], "p"], ["not", "q"])) == {"follows": False}


def test_chain_of_conditionals():
    # p -> q, q -> not r: transitivity gives p -> not r -> true; the converse "not r -> p" -> false.
    premises = [["imp", "p", "q"], ["imp", "q", ["not", "r"]]]
    assert GEN.solve(_prop(premises, ["imp", "p", ["not", "r"]])) == {"follows": True}
    assert GEN.solve(_prop(premises, ["imp", ["not", "r"], "p"])) == {"follows": False}


# ---- must ---------------------------------------------------------------------------------


def test_must_picks_the_only_entailed_option():
    # All S are M, No M are P. B "No S are P": every S is an M and no M is a P -> entailed.
    # A "All M are S": M may have non-S members -> no. C "Some P are M": contradicts No M are P -> no.
    # D "All P are S": P is non-empty and disjoint from S -> false -> no. Gold B.
    world = {
        "kind": "must",
        "system": "categorical",
        "premises": [_s("all", "S", "M"), _s("no", "M", "P")],
        "options": {
            "A": _s("all", "M", "S"),
            "B": _s("no", "S", "P"),
            "C": _s("some", "P", "M"),
            "D": _s("all", "P", "S"),
        },
    }
    assert GEN.solve(world) == {"must": "B"}


# ---- knights ------------------------------------------------------------------------------


def _knights(statements: list[tuple[str, Any]], n: int = 2) -> dict[str, Any]:
    ids = ["a", "b", "c"][:n]
    letters = "ABCDEFGH"
    assigns = [dict(zip(ids, bits, strict=True)) for bits in itertools.product((True, False), repeat=n)]
    return {
        "kind": "knights",
        "people": [{"id": i, "name": i.upper()} for i in ids],
        "statements": [{"speaker": s, "says": f, "form": "knave", "others": []} for s, f in statements],
        "options": dict(zip(letters, assigns, strict=False)),
        "visitor": None,
    }


def test_smallest_knights_world():
    # Options in order: A (a knight, b knight), B (knight, knave), C (knave, knight), D (knave, knave).
    # b says "a and I are both knaves". If b were a knight the statement would be true, making b a
    # knave: impossible. So b is a knave and the statement is false: not both knaves, so a is a
    # knight. a says "b is a knave": true, consistent. Unique: a knight, b knave -> B.
    world = _knights([("a", ["not", "b"]), ("b", ["and", ["not", "a"], ["not", "b"]])])
    assert GEN.solve(world) == {"roles": "B"}


def test_knights_counting_statement():
    # Three islanders; a says "exactly 1 of us is a knight", b says "a is a knave", c says
    # "b and I are the same kind".
    # Try a knight: exactly one knight, so b, c knaves; b says "a is a knave" (false, ok for a knave);
    #   c (knave) says b, c same kind: both knaves -> true, but a knave must lie -> contradiction.
    # So a is a knave: b's statement is true -> b knight. c's statement "b and c same": if c knight,
    #   true (both knights) -> consistent, and a's "exactly 1" is false (2 knights): ok for a knave.
    #   If c knave, statement false (knight vs knave), consistent for a knave, but then exactly one
    #   knight (b) makes a's statement true while a is a knave -> contradiction.
    # Unique: a knave, b knight, c knight. Options order (T/F product): a=F,b=T,c=T is index 4 -> E.
    world = _knights(
        [("a", ["exactly", 1, ["a", "b", "c"]]), ("b", ["not", "a"]), ("c", ["iff", "c", "b"])],
        n=3,
    )
    assert GEN.solve(world) == {"roles": "E"}


# ---- ordering -----------------------------------------------------------------------------


def _ordering(constraints: list[dict[str, Any]], slot: int) -> dict[str, Any]:
    return {
        "kind": "ordering",
        "items": [{"id": x, "name": x} for x in ("a", "b", "c", "d")],
        "constraints": constraints,
        "slot": slot,
        "unknown_id": "open",
    }


def test_ordering_undetermined_then_settled_by_the_gate_log():
    # a is first; c and d are adjacent. Orders: abcd, abdc, acdb, adcb -> position 2 is b, c or d
    # -> undetermined; position 1 is always a.
    base = [{"kind": "at", "a": "a", "pos": 1}, {"kind": "adjacent", "a": "c", "b": "d"}]
    assert GEN.solve(_ordering(base, 2)) == {"slot": "open"}
    assert GEN.solve(_ordering(base, 1)) == {"slot": "a"}
    # Gate log: b at 06:10, c at 06:00, so c arrived before b: leaves acdb and adcb.
    # Position 4 is b in both -> b; position 2 is c or d -> still undetermined.
    gated = [*base, {"kind": "gate", "a": "b", "ta": "06:10", "b": "c", "tb": "06:00"}]
    assert GEN.solve(_ordering(gated, 4)) == {"slot": "b"}
    assert GEN.solve(_ordering(gated, 2)) == {"slot": "open"}


def test_ordering_immediately_after_versus_before():
    # d is immediately after a, a is not first, b before c, c before a.
    # a in position 2 or 3 (d must follow). a=2: d=3, b and c in 1 and 4, but b, c both before a -> no.
    # a=3: d=4, b and c in 1, 2 with b before c -> bcad. Unique: position 2 -> c.
    cons = [
        {"kind": "next", "a": "a", "b": "d"},
        {"kind": "not_at", "a": "a", "pos": 1},
        {"kind": "before", "a": "b", "b": "c"},
        {"kind": "before", "a": "c", "b": "a"},
    ]
    assert GEN.solve(_ordering(cons, 2)) == {"slot": "c"}


def test_ordering_apart_boundary():
    # a first, b second, b and c not consecutive. c cannot be third (distance 1 from b), so c is
    # fourth (distance 2 is allowed) and d third -> position 3 is d, position 4 is c.
    cons = [
        {"kind": "at", "a": "a", "pos": 1},
        {"kind": "at", "a": "b", "pos": 2},
        {"kind": "apart", "a": "b", "b": "c"},
    ]
    assert GEN.solve(_ordering(cons, 3)) == {"slot": "d"}
    assert GEN.solve(_ordering(cons, 4)) == {"slot": "c"}


# ---- generated worlds and rendering -------------------------------------------------------


@cache
def _pairs(n: int = 60) -> list[tuple[dict[str, Any], Any, Any]]:
    out = []
    for index in range(n):
        world = GEN.sample_world(GEN.world_rng(21, index), index)
        fair, stress = GEN.cases_for_world(21, index)
        out.append((world, fair, stress))
    return out


QIDS = {
    "syllogism": "follows",
    "propositional": "follows",
    "must": "must",
    "knights": "roles",
    "ordering": "slot",
}


@pytest.mark.parametrize("index", range(60))
def test_fair_has_derived_facts_and_stress_does_not(index):
    world, fair, stress = _pairs()[index]
    fair_text, stress_text = render(fair.request["state"]), render(stress.request["state"])
    kind = world["kind"]
    if kind in ("syllogism", "propositional", "must"):
        assert ("Together these give" in fair_text) == bool(world["chains"])
        assert "Together these give" not in stress_text
    elif kind == "knights":
        assert fair_text.count("true exactly when") == len(world["statements"])
        assert "true exactly when" not in stress_text
        assert "Visitors" not in fair_text
    else:
        gates = [c for c in world["constraints"] if c["kind"] == "gate"]
        assert gates and fair_text.count("Per the gate log") == len(gates)
        assert "Per the gate log" not in stress_text
        for c in gates:
            assert c["ta"] in fair_text and c["tb"] in fair_text


def test_question_ids_options_and_controls():
    for world, fair, stress in _pairs():
        qid = QIDS[world["kind"]]
        assert set(fair.questions) == {qid} and fair.questions == stress.questions
        question = fair.questions[qid]
        if world["kind"] == "ordering":
            assert sorted(question["criteria"]) == sorted(
                [i["id"] for i in world["items"]] + [world["unknown_id"]]
            )
        elif question["type"] == "choice":
            assert sorted(question["criteria"]) == sorted(world["options"])
        for case in (fair, stress):
            assert case.meta.control == (not case.meta.traps)
            if case.meta.control:
                assert all(t.startswith("shape:") for t in case.meta.tags)


def test_gold_spreads_over_sorted_positions():
    ranks = set()
    for _, fair, _ in _pairs():
        q = next(iter(fair.questions.values()))
        if q["type"] == "choice":
            ranks.add(sorted(q["criteria"]).index(fair.gold[next(iter(fair.questions))].answer))
    assert len(ranks) >= 4


def test_stress_premises_keep_the_gold():
    for index in range(150):
        world = GEN.sample_world(GEN.world_rng(5, index), index)
        if world["kind"] not in ("syllogism", "propositional", "must"):
            continue
        gold = next(iter(GEN.solve(world).values()))
        base, distractors = _premise_set(world, "stress")
        assert _entail_answer(world, base + distractors) == gold


def test_render_is_deterministic_per_regime():
    world = GEN.sample_world(GEN.world_rng(4, 2), 2)
    a = GEN.render(world, "stress", random.Random("x"))
    b = GEN.render(world, "stress", random.Random("x"))
    assert a.request == b.request
