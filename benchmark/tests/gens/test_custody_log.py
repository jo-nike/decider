"""G03 `custody_log`: hand-worked gold fixtures and rendering checks (spec: specs/families/custody_log.md)."""

from __future__ import annotations

import copy
import random
import re
from typing import Any

import pytest

from s1bench.canon import dumps_compact
from s1bench.gens import get_generator
from s1bench.gens.g03_custody_log import STATUSES, fired_traps
from s1bench.schema import clef_option_order

GEN = get_generator("custody_log")
TID = "CRN4471093825QC"
LOOK = "CRN4471039825QC"  # adjacent digits 9 and 3 transposed
IDENT = {s: s for s in STATUSES}
LETTERS = dict(zip(STATUSES, "DAFBCE", strict=True))  # at_station=D, on_route=A, delivered=F, ...


def ev(eid: str, ts: str, etype: str, loc: str | None = None, **kw: Any) -> dict[str, Any]:
    return {
        "id": eid,
        "tracking_id": kw.get("tid", TID),
        "ts": f"2026-10-03T{ts}" if len(ts) == 5 else ts,
        "type": etype,
        "location": loc,
        "route": None,
        "note": None,
        "target": kw.get("target"),
        "field": kw.get("field"),
        "value": kw.get("value"),
    }


def world(events: list[dict[str, Any]], delivered: bool = False, visited: str | None = None, ids=None):
    codes = {e["location"] for e in events if e["location"]} | ({visited} if visited else set())
    return {
        "carrier": "Colis Rive-Nord",
        "tracking_id": TID,
        "stations": {c: f"Place {c}" for c in sorted(codes)},
        "events": events,
        "ask": {"delivered": delivered, "visited": visited is not None},
        "visited_station": visited,
        "option_ids": dict(ids or IDENT),
        "scenario": "control",
        "style": {"q": 0, "rules": 0, "ts": 0},
    }


FIXTURES: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    (
        # Smallest feasible world: a single ARRIVE at LVO3. Latest remaining scan = ARRIVE ->
        # at_station; LVO3 is in the visited set -> true; not delivered.
        "single_arrive",
        world([ev("E1", "08:00", "ARRIVE", "LVO3")], delivered=True, visited="LVO3"),
        {"where": "at_station", "delivered": False, "visited": True},
    ),
    (
        # VOID of the last event: ARRIVE 08:00, SORT 09:00, DELIVERED 10:00 (all LVO3), VOID of E3
        # at 10:30. Remaining: E1, E2; latest = SORT 09:00 -> at_station; delivered false.
        "void_last_event",
        world(
            [
                ev("E1", "08:00", "ARRIVE", "LVO3"),
                ev("E2", "09:00", "SORT", "LVO3"),
                ev("E3", "10:00", "DELIVERED", "LVO3"),
                ev("E4", "10:30", "VOID", target="E3"),
            ],
            delivered=True,
        ),
        {"where": "at_station", "delivered": False},
    ),
    (
        # CORRECT changes a location: LOAD E3 stored at BRS2, corrected to LVO3. Visited set after
        # correction = {LVO3}; BRS2 -> false. Latest scan LOAD 10:00 -> on_route.
        "correct_location_away",
        world(
            [
                ev("E1", "08:00", "ARRIVE", "LVO3"),
                ev("E2", "09:00", "SORT", "LVO3"),
                ev("E3", "10:00", "LOAD", "BRS2"),
                ev("E4", "10:40", "CORRECT", target="E3", field="location", value="LVO3"),
            ],
            visited="BRS2",
        ),
        {"where": "on_route", "visited": False},
    ),
    (
        # Out of order lines: listed LOAD 12:00 last, but ARRIVE at TRB5 15:00 is the latest by
        # timestamp -> at_station. Visited TRB5 -> true.
        "out_of_order_lines",
        world(
            [
                ev("E7", "15:00", "ARRIVE", "TRB5"),
                ev("E2", "09:00", "ARRIVE", "LVO3"),
                ev("E5", "12:00", "LOAD", "LVO3"),
            ],
            visited="TRB5",
        ),
        {"where": "at_station", "visited": True},
    ),
    (
        # Lookalike tracking id: a DELIVERED at 18:00 and a scan at GRB4 belong to LOOK, not TID.
        # Own scans: ARRIVE 08:00, OUT_FOR_DELIVERY 11:00 -> on_route; GRB4 not visited -> false;
        # delivered false. Letter ids: on_route = "A".
        "lookalike_ignored",
        world(
            [
                ev("E1", "08:00", "ARRIVE", "BCV1"),
                ev("E9", "09:30", "SORT", "GRB4", tid=LOOK),
                ev("E2", "11:00", "OUT_FOR_DELIVERY", "BCV1"),
                ev("E8", "18:00", "DELIVERED", "BCV1", tid=LOOK),
            ],
            delivered=True,
            visited="GRB4",
            ids=LETTERS,
        ),
        {"where": "A", "delivered": False, "visited": False},
    ),
    (
        # Timestamp tie (boundary): HOLD and SORT both at 10:00; the later-listed line (SORT)
        # counts as later -> at_station.
        "tie_broken_by_line_position",
        world(
            [
                ev("E1", "08:00", "ARRIVE", "LVO3"),
                ev("E2", "10:00", "HOLD", "LVO3"),
                ev("E3", "10:00", "SORT", "LVO3"),
            ]
        ),
        {"where": "at_station"},
    ),
    (
        # Corrected and voided: HOLD E2 is corrected to EXCEPTION, then voided. VOID wins; latest
        # remaining = ARRIVE 08:00 -> at_station.
        "void_beats_correct",
        world(
            [
                ev("E1", "08:00", "ARRIVE", "LVO3"),
                ev("E2", "09:00", "HOLD", "LVO3"),
                ev("E3", "09:20", "CORRECT", target="E2", field="type", value="EXCEPTION"),
                ev("E4", "09:40", "VOID", target="E2"),
            ]
        ),
        {"where": "at_station"},
    ),
    (
        # Two CORRECTs of one field: the 12:00 one (listed first) is later than the 11:00 one, so
        # the location ends as CHG6. Visited CHG6 -> true. Latest scan SORT 10:00 -> at_station.
        "latest_correct_wins",
        world(
            [
                ev("E1", "10:00", "SORT", "LVO3"),
                ev("E3", "12:00", "CORRECT", target="E1", field="location", value="CHG6"),
                ev("E2", "11:00", "CORRECT", target="E1", field="location", value="BRS2"),
            ],
            visited="CHG6",
        ),
        {"where": "at_station", "visited": True},
    ),
    (
        # CORRECT of type on the last scan: E3 stored EXCEPTION, corrected to DELIVERED ->
        # delivered (letter "F"); delivered true. A CORRECT targeting a lookalike line is ignored.
        "type_corrected_to_delivered",
        world(
            [
                ev("E1", "08:00", "OUT_FOR_DELIVERY", "BCV1"),
                ev("E3", "11:00", "EXCEPTION", "BCV1"),
                ev("E9", "11:30", "RETURN", "BCV1", tid=LOOK),
                ev("E4", "12:00", "CORRECT", target="E3", field="type", value="DELIVERED"),
                ev("E5", "12:10", "CORRECT", target="E9", field="type", value="HOLD"),
            ],
            delivered=True,
            ids=LETTERS,
        ),
        {"where": "F", "delivered": True},
    ),
]


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_gold(name, w, expected):
    assert GEN.solve(copy.deepcopy(w)) == expected


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_renders_both_regimes(name, w, expected):
    for regime in ("fair", "stress"):
        rendered = GEN.render(w, regime, random.Random(0))
        assert set(rendered.request["questions"]) == set(expected)


def test_fixture_traps():
    by_name = {name: w for name, w, _ in FIXTURES}
    assert fired_traps(by_name["void_last_event"], "fair") == ["void_last_event"]
    assert fired_traps(by_name["correct_location_away"], "stress") == ["correct_changes_location"]
    assert fired_traps(by_name["out_of_order_lines"], "stress") == ["out_of_order"]
    assert fired_traps(by_name["out_of_order_lines"], "fair") == []
    assert fired_traps(by_name["lookalike_ignored"], "stress") == ["lookalike_tracking_id"]
    assert fired_traps(by_name["single_arrive"], "stress") == []


VOID_FACT = re.compile(r"cancels \S+ \(the [A-Z_]+ scan at ")
CORRECT_FACT = re.compile(r"corrects \S+ \(the [A-Z_]+ scan of ")


def _text(state: Any) -> str:
    return state if isinstance(state, str) else dumps_compact(state)


def test_renderings_match_spec():
    controls = {"fair": 0, "stress": 0}
    n = 0
    for index in range(120):
        cases = GEN.cases_for_world(seed=21, index=index)
        w = cases[0].provenance.world
        assert w is not None
        fair, stress = cases
        assert fair.regime == "fair" and stress.regime == "stress"
        expected = {"where"} | ({"delivered"} if w["ask"]["delivered"] else set())
        expected |= {"visited"} if w["ask"]["visited"] else set()
        assert set(fair.questions) == expected
        assert fair.questions == stress.questions
        assert set(fair.questions["where"]["criteria"]) == set(w["option_ids"].values())
        assert 15 <= len(w["events"]) <= 40
        fair_text, stress_text = _text(fair.request["state"]), _text(stress.request["state"])
        own_types = {e["type"] for e in w["events"] if e["tracking_id"] == w["tracking_id"]}
        # fair carries the precomputed VOID/CORRECT target facts; stress never does
        assert bool(VOID_FACT.search(fair_text)) == ("VOID" in own_types), fair.id
        assert bool(CORRECT_FACT.search(fair_text)) == ("CORRECT" in own_types), fair.id
        assert not VOID_FACT.search(stress_text) and not CORRECT_FACT.search(stress_text)
        # fair shows only this parcel's lines; stress shows the lookalikes too
        others = {e["tracking_id"] for e in w["events"]} - {w["tracking_id"]}
        assert others and not any(o in fair_text for o in others)
        assert all(o in stress_text for o in others)
        assert set(fair.meta.traps) <= set(stress.meta.traps)
        for case in cases:
            controls[case.regime] += case.meta.control
            assert case.meta.control == (not case.meta.traps)
            assert 1 <= case.meta.difficulty <= 5
            if case.meta.control:
                assert all(t.startswith("shape:") for t in case.meta.tags)
        n += 1
    assert controls["fair"] / n >= 0.25 and controls["stress"] / n >= 0.25


def test_gold_not_always_first():
    ranks = set()
    for index in range(60):
        case = GEN.cases_for_world(seed=4, index=index)[0]
        order = clef_option_order(case.questions["where"])
        ranks.add(order.index(str(case.gold["where"].answer)))
    assert ranks == set(range(6))


def test_scenario_trap_fires():
    for index in range(60):
        w = GEN.sample_world(GEN.world_rng(8, index), index)
        stress = fired_traps(w, "stress")
        if w["scenario"] == "control":
            assert stress == []
        else:
            trap = {
                "void": "void_last_event",
                "correct": "correct_changes_location",
                "out_of_order": "out_of_order",
                "lookalike": "lookalike_tracking_id",
            }[w["scenario"]]
            assert trap in stress
