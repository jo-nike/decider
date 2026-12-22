"""G20 `needle`: hand-worked gold fixtures and rendering checks (spec: specs/families/needle.md)."""

from __future__ import annotations

import copy
import random
import re
from collections import Counter
from typing import Any

import pytest

from s1bench.gens import get_generator
from s1bench.gens.g20_needle import CONTROL_SHAPES, GENERATOR, PATTERNS, THEMES, TRAPS, _binding, _traps
from s1bench.schema import FAIR_MAX_TOKENS, clef_option_order
from s1bench.tokens import CLEF_MAX_TOKENS, count_clef, render

GEN = get_generator("needle")

NOUL_QIDS = {"hold", "qa", "gate", "depart", "damage", "flag", "cancel", "status"}
CHOICE_QIDS = {"door", "dock", "slot", "spot", "hub", "dest", "driver", "crew"}


def st(
    msg: str, pos: int, entity: str, value: Any, ctx: str = "here", role: str = "needle"
) -> dict[str, Any]:
    """A plain statement of the asked attribute."""
    return {
        "msg": msg,
        "pos": pos,
        "kind": "set",
        "entity": entity,
        "ctx": ctx,
        "value": value,
        "refers_to": None,
        "role": role,
    }


def fu(
    msg: str, pos: int, kind: str, refers_to: str, value: Any = None, role: str = "followup"
) -> dict[str, Any]:
    """A follow-up (amend, retract or confirm) that cites ``refers_to`` and names no entity."""
    return {
        "msg": msg,
        "pos": pos,
        "kind": kind,
        "entity": None,
        "ctx": None,
        "value": value,
        "refers_to": refers_to,
        "role": role,
    }


def world(events: list[dict[str, Any]], **over: Any) -> dict[str, Any]:
    """A noul lot world (target 4417, lookalikes 4471 / 4418 / 4407); fixtures override what matters."""
    base: dict[str, Any] = {
        "theme": "lot",
        "site": "Entrepôt Lévis-Est",
        "other_site": "Centre Beauport",
        "channel": "#qa-desk",
        "date": "2026-06-14",
        "other_date": "2026-06-09",
        "kind": "noul",
        "qid": "hold",
        "q_style": 0,
        "target": "4417",
        "lookalikes": ["4471", "4418", "4407"],
        "options": None,
        "depth": next((e["pos"] // 10 for e in events if e["role"] == "needle"), 50),
        "pattern": "ctl_plain",
        "events": events,
        "style": "log",
        "tokens": {"fair": 1200, "stress": 8600},
        "pad_seed": 12345,
        "templates": {e["msg"]: 0 for e in events},
        "authors": {e["msg"]: 0 for e in events},
    }
    base.update(over)
    return base


DOORS = {"d07": "Door 7", "d12": "Door 12", "d21": "Door 21", "d04": "Door 4"}
SLOTS = {"y04": "Yard slot 4", "y22": "Yard slot 22", "y30": "Yard slot 30"}
CHOICE = {"kind": "choice", "qid": "door", "options": dict(DOORS)}

FIXTURES: list[tuple[str, dict[str, Any], dict[str, Any], set[str]]] = [
    (
        # Smallest world: one statement, the needle at 10% says lot 4417 is on hold -> true.
        # Every reader agrees: a control.
        "single_needle",
        world([st("M-AAAA", 100, "4417", True)]),
        {"hold": True},
        set(),
    ),
    (
        # Retraction restores the earlier statement: 20% not on hold (D), 50% on hold (A), 70%
        # retracts A. A is withdrawn, so D is the latest assignment in force -> false.
        # unresolved_reference (no follow-ups) and later_retraction (no retractions) keep A -> true.
        # The first assignment in force is D (false), so superseded_message does not fire.
        "retraction_restores_earlier",
        world(
            [
                st("M-DDDD", 200, "4417", False, role="earlier"),
                st("M-AAAA", 500, "4417", True),
                fu("M-BBBB", 700, "retract", "M-AAAA"),
            ]
        ),
        {"hold": False},
        {"unresolved_reference", "later_retraction"},
    ),
    (
        # Retraction of a retraction: D false at 20%, A true at 50%, B retracts A at 70%, C retracts
        # B at 80%. Latest first: C stands, so B is withdrawn, so A stands -> true.
        # retraction_chain (every retraction counts) withdraws A and B -> D -> false.
        # superseded_message takes the first assignment in force, D -> false.
        "retraction_of_retraction",
        world(
            [
                st("M-DDDD", 200, "4417", False, role="earlier"),
                st("M-AAAA", 500, "4417", True),
                fu("M-BBBB", 700, "retract", "M-AAAA"),
                fu("M-CCCC", 800, "retract", "M-BBBB"),
            ]
        ),
        {"hold": True},
        {"retraction_chain", "superseded_message"},
    ),
    (
        # A correction that names no lot: A says lot 4417 at door 7 (50%); B at 65% corrects A to
        # door 12. B binds to lot 4417 through A -> d12. Without follow-ups, or first-mention, d07.
        "correction_binds_through_citation",
        world([st("M-AAAA", 500, "4417", "d07"), fu("M-BBBB", 650, "amend", "M-AAAA", "d12")], **CHOICE),
        {"door": "d12"},
        {"unresolved_reference", "superseded_message"},
    ),
    (
        # Correction of a correction: A door 7, B corrects A to door 12, C corrects B to door 21.
        # C binds to lot 4417 through B then A -> d21. Readers that skip follow-ups, or take the
        # first assignment, answer d07.
        "correction_of_correction",
        world(
            [
                st("M-AAAA", 500, "4417", "d07"),
                fu("M-BBBB", 600, "amend", "M-AAAA", "d12"),
                fu("M-CCCC", 700, "amend", "M-BBBB", "d21"),
            ],
            **CHOICE,
        ),
        {"door": "d21"},
        {"unresolved_reference", "superseded_message"},
    ),
    (
        # A correction that is then retracted: A door 7, B corrects to door 12, C retracts B.
        # B is withdrawn -> d07. Only the reader that ignores retractions answers d12.
        "retracted_correction",
        world(
            [
                st("M-AAAA", 500, "4417", "d07"),
                fu("M-BBBB", 600, "amend", "M-AAAA", "d12"),
                fu("M-CCCC", 700, "retract", "M-BBBB"),
            ],
            **CHOICE,
        ),
        {"door": "d07"},
        {"later_retraction"},
    ),
    (
        # A correction of a lookalike's message: A lot 4417 door 7 (50%); L lot 4471 door 21 (60%);
        # B at 70% corrects L to door 12. B binds to 4471, so lot 4417 stays d07. Merging lookalikes
        # gives d12 (B is the latest about 4417 or 4471); binding every correction to the target
        # gives d12 too.
        "correction_of_lookalike",
        world(
            [
                st("M-AAAA", 500, "4417", "d07"),
                st("M-LLLL", 600, "4471", "d21", role="lookalike"),
                fu("M-BBBB", 700, "amend", "M-LLLL", "d12"),
            ],
            **CHOICE,
        ),
        {"door": "d07"},
        {"lookalike_id", "misbound_reference"},
    ),
    (
        # Same id in another context: lot 4417 on hold here at 50%; at 80% another site's lot 4417
        # is relayed as not on hold. Only this site's lot counts -> true.
        "other_site_same_id",
        world(
            [st("M-AAAA", 500, "4417", True), st("M-XXXX", 800, "4417", False, ctx="site", role="context")]
        ),
        {"hold": True},
        {"other_context"},
    ),
    (
        # A correction of an other-date statement: lot 4417 on hold here (50%); the 06-09 notes say
        # it was on hold that day (60%); B at 70% corrects that dated note to not on hold. B binds to
        # (4417, date), not to today's lot -> true. Ignoring context, or binding B to the target,
        # gives false.
        "correction_of_other_date",
        world(
            [
                st("M-AAAA", 500, "4417", True),
                st("M-XXXX", 600, "4417", True, ctx="date", role="context"),
                fu("M-BBBB", 700, "amend", "M-XXXX", False),
            ]
        ),
        {"hold": True},
        {"other_context", "misbound_reference"},
    ),
    (
        # Stale retraction (control): D false at 20%, A true at 50%, B retracts D at 70%. A is
        # still the latest assignment in force -> true, and it is also the first one in force.
        "stale_retraction_control",
        world(
            [
                st("M-DDDD", 200, "4417", False, role="earlier"),
                st("M-AAAA", 500, "4417", True),
                fu("M-BBBB", 700, "retract", "M-DDDD"),
            ]
        ),
        {"hold": True},
        set(),
    ),
    (
        # Retraction chain whose values agree (control): D true, A true, B retracts A, C retracts B.
        # The naive chain reader falls back to D, which is also true.
        "agreeing_chain_control",
        world(
            [
                st("M-DDDD", 200, "4417", True, role="earlier"),
                st("M-AAAA", 500, "4417", True),
                fu("M-BBBB", 700, "retract", "M-AAAA"),
                fu("M-CCCC", 800, "retract", "M-BBBB"),
            ]
        ),
        {"hold": True},
        set(),
    ),
    (
        # A confirmation changes nothing (control): A at 90% true, B at 94% confirms A -> true.
        "confirming_followup",
        world([st("M-AAAA", 900, "4417", True), fu("M-BBBB", 940, "confirm", "M-AAAA")]),
        {"hold": True},
        set(),
    ),
    (
        # Lookalike after the needle: lot 4417 at door 7 (10%), then lot 4471 at door 12 (11.5%).
        # Only exact ids count -> d07. Merging 4471 into 4417 gives d12.
        "lookalike_after_needle",
        world(
            [st("M-AAAA", 100, "4417", "d07"), st("M-CCCC", 115, "4471", "d12", role="lookalike")], **CHOICE
        ),
        {"door": "d07"},
        {"lookalike_id"},
    ),
    (
        # Superseded: trailer TR-5182 in slot 4 at 6%, then slot 22 at the needle (10%) -> y22.
        # The first-assignment reader answers y04.
        "superseded_earlier",
        world(
            [st("M-DDDD", 60, "TR-5182", "y04", role="earlier"), st("M-AAAA", 100, "TR-5182", "y22")],
            theme="trailer",
            target="TR-5182",
            lookalikes=["TR-5128", "TR-1582", "TR-5181"],
            kind="choice",
            qid="slot",
            options=dict(SLOTS),
        ),
        {"slot": "y22"},
        {"superseded_message"},
    ),
    (
        # Adjacent positions listed out of order: 899 then 900. The greater pos decides -> false.
        "adjacent_positions_out_of_order",
        world([st("M-AAAA", 900, "4417", False), st("M-EEEE", 899, "4417", True, role="earlier")]),
        {"hold": False},
        {"superseded_message"},
    ),
    (
        # Lookalike plus correction (route theme): route 318 gagnon (50%); B at 80% corrects it to
        # cote; route 381 (lookalike) assigned lavoie at 81%. Latest assignment for 318 -> cote.
        # Merging ids gives lavoie; skipping follow-ups or first-mention gives gagnon.
        "lookalike_and_correction",
        world(
            [
                st("M-AAAA", 500, "318", "gagnon"),
                fu("M-BBBB", 800, "amend", "M-AAAA", "cote"),
                st("M-CCCC", 810, "381", "lavoie", role="lookalike"),
            ],
            theme="route",
            target="318",
            lookalikes=["381", "319", "328"],
            kind="choice",
            qid="driver",
            options={"cote": "Hugo Côté", "gagnon": "Luc Gagnon", "lavoie": "Annie Lavoie"},
        ),
        {"driver": "cote"},
        {"lookalike_id", "unresolved_reference", "superseded_message"},
    ),
    (
        # Retraction of a retracted correction (pallet theme): A not damaged (50%); B corrects A to
        # damaged (60%); C retracts B (70%); D retracts C (80%). D stands, C is withdrawn, B stands
        # -> true. Skipping follow-ups gives A (false); the naive chain withdraws B and C (false);
        # the first assignment in force is A (false).
        "retracted_retraction_of_correction",
        world(
            [
                st("M-AAAA", 500, "P-20931", False),
                fu("M-BBBB", 600, "amend", "M-AAAA", True),
                fu("M-CCCC", 700, "retract", "M-BBBB"),
                fu("M-DDDD", 800, "retract", "M-CCCC"),
            ],
            theme="pallet",
            target="P-20931",
            lookalikes=["P-20913", "P-20981", "P-29031"],
            qid="damage",
        ),
        {"damage": True},
        {"unresolved_reference", "retraction_chain", "superseded_message"},
    ),
]


@pytest.mark.parametrize(("name", "w", "expected", "traps"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_gold(name, w, expected, traps):
    assert GEN.solve(copy.deepcopy(w)) == expected


@pytest.mark.parametrize(("name", "w", "expected", "traps"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_traps(name, w, expected, traps):
    assert {t for t, on in _traps(w).items() if on} == traps


@pytest.mark.parametrize(("name", "w", "expected", "traps"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_renders_both_regimes(name, w, expected, traps):
    states = {}
    for regime in ("fair", "stress"):
        rendered = GEN.render(copy.deepcopy(w), regime, random.Random(0))
        assert set(rendered.request["questions"]) == set(expected)
        assert sorted(rendered.traps) == sorted(traps)
        assert rendered.control == (not traps)
        states[regime] = render(rendered.request["state"])
        for event in w["events"]:
            assert event["msg"] in states[regime]
    assert len(states["stress"]) > len(states["fair"])


def test_follow_up_texts_cite_without_naming():
    """Follow-ups name only the cited message id; context statements name the other site or date."""
    for index in range(120):
        w = GEN.sample_world(GEN.world_rng(9, index), index)
        ids = [w["target"], *w["lookalikes"]]
        for event in w["events"]:
            text = GENERATOR._event_text(w, event)
            if event["kind"] == "set":
                assert event["entity"] in text
                if event["ctx"] == "site":
                    assert w["other_site"] in text
                elif event["ctx"] == "date":
                    assert w["other_date"] in text
                else:
                    assert w["other_site"] not in text and w["other_date"] not in text
            else:
                assert event["refers_to"] in text
                assert not any(re.search(rf"(?<![\w-]){re.escape(x)}(?!\d)", text) for x in ids), text
                # a follow-up about another site or date names it; one about here names neither
                ctx = _binding(w, event)[1]
                assert (w["other_site"] in text) == (ctx == "site"), text
                assert (w["other_date"] in text) == (ctx == "date"), text


def _value_phrases(w: dict[str, Any], value: Any, tense: str) -> list[str]:
    theme = THEMES[w["theme"]]
    if w["kind"] == "noul":
        return list(theme[f"{tense}_true" if value is True else f"{tense}_false"])
    vt = GENERATOR._value_text(w, value)
    return [p.format(v=vt) for p in theme[f"{tense}_choice"]]


def test_context_corrections_use_past_tense():
    """A correction whose cited message is about another site or date states its value with a
    past-tense phrase; one about this site today uses a present-tense phrase."""
    seen = Counter()
    for index in range(300):
        w = GEN.sample_world(GEN.world_rng(31, index), index)
        for event in w["events"]:
            if event["kind"] != "amend":
                continue
            text = GENERATOR._event_text(w, event)
            ctx = _binding(w, event)[1]
            past = any(p in text for p in _value_phrases(w, event["value"], "past"))
            present = any(p in text for p in _value_phrases(w, event["value"], "amend"))
            assert past == (ctx != "here") and present == (ctx == "here"), (ctx, text)
            seen[ctx] += 1
    assert seen["here"] and seen["site"] and seen["date"]


@pytest.mark.parametrize("seed", range(6))
def test_hand_worked_context_follow_ups(seed):
    """Hand-worked: M-XXXX is the 2026-06-09 note (lot 4417 on hold that day); M-BBBB corrects it
    to not on hold, M-CCCC confirms it, M-DDDD retracts it and M-EEEE retracts M-DDDD. Every
    follow-up binds to (4417, date), so each names 2026-06-09, none names the other site, and the
    correction says "was"/"did"/"carried" (past), never today's "is not on hold". The gold stays
    true (M-AAAA, this site), whatever the phrasing seed."""
    events = [
        st("M-AAAA", 500, "4417", True),
        st("M-XXXX", 600, "4417", True, ctx="date", role="context"),
        fu("M-BBBB", 650, "amend", "M-XXXX", False),
        fu("M-CCCC", 700, "confirm", "M-XXXX"),
        fu("M-DDDD", 750, "retract", "M-XXXX"),
        fu("M-EEEE", 800, "retract", "M-DDDD"),
    ]
    w = world(events)
    w["templates"] = {e["msg"]: seed * 7919 + i for i, e in enumerate(events)}
    assert GEN.solve(copy.deepcopy(w)) == {"hold": True}
    for event in events[2:]:
        text = GENERATOR._event_text(w, event)
        assert "2026-06-09" in text and "Centre Beauport" not in text, text
        assert event["refers_to"] in text
    amend = GENERATOR._event_text(w, events[2])
    assert any(p in amend for p in THEMES["lot"]["past_false"]), amend
    assert not any(p in amend for p in THEMES["lot"]["amend_false"]), amend
    # the same correction of a statement about this site today stays in the present tense
    here = world([st("M-AAAA", 500, "4417", True), fu("M-BBBB", 650, "amend", "M-AAAA", False)])
    here["templates"] = {"M-AAAA": 0, "M-BBBB": seed}
    text = GENERATOR._event_text(here, here["events"][1])
    assert any(p in text for p in THEMES["lot"]["amend_false"]), text
    assert "2026-06-09" not in text and "Centre Beauport" not in text


def test_filler_follow_ups_name_the_context_they_cite():
    """Filler follow-ups citing a statement framed at another site or date (or a retraction of
    one) name that site or date; those citing a statement about here name neither."""
    seen = 0
    for index in range(20):
        w = GEN.sample_world(GEN.world_rng(19, index), index)
        texts = {mid: t for mid, _, t, _ in GENERATOR._padding(w, 9000)}
        for mid, text in texts.items():
            refs = [r for r in re.findall(r"M-[A-Z0-9]{4}", text) if r != mid]
            if not refs:
                continue
            cited = texts[refs[0]]
            for marker in (w["other_site"], w["other_date"]):
                assert (marker in cited) == (marker in text), (cited, text)
            seen += w["other_site"] in cited or w["other_date"] in cited
    assert seen >= 20


def test_no_reading_rules_in_state():
    """The header defines ids and per-site numbering but never says how to resolve statements."""
    for index in range(40):
        fair = GEN.cases_for_world(seed=13, index=index)[0]
        state = fair.request["state"]
        head = state["policy"] if isinstance(state, dict) else state.split("\n\n", 1)[0]
        for word in ("latest", "decides", "match exactly", "replaces", "retract", "correct"):
            assert word not in head.lower(), (fair.id, word)


def test_padding_carries_same_topic_and_follow_ups():
    """Filler cites earlier filler with corrections and retractions, and mentions the target and
    lookalike ids without the asked attribute, so neither is a cue for the relevant events."""
    follow_up_words = ("Correction to", "Retracting", "disregard", "Ignore M-", "Withdrawing", "scratch that")
    seen_target = seen_follow = 0
    for index in range(20):
        w = GEN.sample_world(GEN.world_rng(17, index), index)
        relevant = {e["msg"] for e in w["events"]}
        fillers = GENERATOR._padding(w, 9000)
        texts = [t for mid, _, t, _ in fillers if mid not in relevant]
        seen_target += any(w["target"] in t for t in texts)
        seen_follow += sum(any(word in t for word in follow_up_words) for t in texts) >= 3
        filler_ids = {mid for mid, *_ in fillers}
        for text in texts:  # filler never cites a relevant message
            assert not any(m in text for m in relevant)
        cited = set(re.findall(r"M-[A-Z0-9]{4}", " ".join(texts)))
        assert cited <= filler_ids
    assert seen_target >= 18 and seen_follow >= 18


def _lines(state: Any) -> list[str]:
    if isinstance(state, str):
        return state.splitlines()
    return [render(m) for m in state["messages"]]


def test_renderings_match_spec():
    controls = 0
    n = 0
    for index in range(60):
        fair, stress = GEN.cases_for_world(seed=21, index=index)
        w = fair.provenance.world
        assert w is not None
        assert fair.regime == "fair" and stress.regime == "stress"
        assert fair.questions == stress.questions  # same ids, wording, options
        (qid,) = fair.questions
        assert qid == w["qid"]
        if w["kind"] == "noul":
            assert qid in NOUL_QIDS and fair.questions[qid]["type"] == "noul"
        else:
            assert qid in CHOICE_QIDS and fair.questions[qid]["criteria"] == w["options"]
            assert len(w["options"]) in (3, 4, 6)
        assert w["target"] in fair.questions[qid]["instructions"]
        # token budgets: fair within the fair limit, stress longer and under Clef's input limit
        fair_total = count_clef(fair.request).total
        stress_total = count_clef(stress.request).total
        assert 1000 <= fair_total <= FAIR_MAX_TOKENS, fair.id
        assert fair_total < stress_total < CLEF_MAX_TOKENS, stress.id
        assert stress_total > 8000, stress.id
        # the regimes differ only in padding: the relevant-event lines are identical
        fair_lines, stress_lines = _lines(fair.request["state"]), _lines(stress.request["state"])
        relevant = {e["msg"] for e in w["events"]}
        f_rel = [ln for ln in fair_lines if any(m in ln for m in relevant)]
        s_rel = [ln for ln in stress_lines if any(m in ln for m in relevant)]
        assert f_rel == s_rel and len(f_rel) >= len(w["events"])
        # needle depth by share of the rendered state
        needle = next(e for e in w["events"] if e["role"] == "needle")
        for case in (fair, stress):
            text = render(case.request["state"])
            assert abs(text.index(needle["msg"]) / len(text) - w["depth"] / 100) < 0.08, case.id
            assert f"depth:{w['depth']}" in case.meta.tags
            assert case.meta.control == (not case.meta.traps)
            assert case.meta.control == (w["pattern"] in CONTROL_SHAPES)
            assert 1 <= case.meta.difficulty <= 5
        assert fair.meta.traps == stress.meta.traps
        controls += fair.meta.control
        n += 1
    assert controls / n >= 0.25


def test_every_pattern_and_trap_occurs():
    patterns: Counter[str] = Counter()
    fired: Counter[str] = Counter()
    for index in range(len(PATTERNS) * 4):
        w = GEN.sample_world(GEN.world_rng(23, index), index)
        patterns[w["pattern"]] += 1
        fired.update(t for t, on in _traps(w).items() if on)
    assert set(patterns) == set(PATTERNS) and set(patterns.values()) == {4}
    assert set(fired) == set(TRAPS)


def test_lookalike_ids_are_close_but_distinct():
    for index in range(80):
        w = GEN.sample_world(GEN.world_rng(5, index), index)
        digits = re.sub(r"\D", "", w["target"])
        first = re.sub(r"\D", "", w["lookalikes"][0])
        assert first != digits and sorted(first) == sorted(digits)
        assert len(set(w["lookalikes"]) | {w["target"]}) == 4
        for other in w["lookalikes"][1:]:
            od = re.sub(r"\D", "", other)
            assert sorted(od) == sorted(digits) or sum(a != b for a, b in zip(od, digits, strict=True)) == 1


def test_gold_not_always_first():
    ranks = set()
    for index in range(80):
        case = GEN.cases_for_world(seed=4, index=index)[0]
        (qid,) = case.questions
        if case.questions[qid]["type"] == "choice":
            ranks.add(clef_option_order(case.questions[qid]).index(str(case.gold[qid].answer)))
    assert {0, 1, 2} <= ranks
