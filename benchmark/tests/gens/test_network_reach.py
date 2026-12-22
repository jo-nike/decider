"""G07 network_reach: hand-worked gold fixtures and rendering checks."""

from __future__ import annotations

import copy
import re
from typing import Any

from s1bench.gens import get_generator
from s1bench.gens.g07_network_reach import GENERATOR, analyse, arrival, hhmm
from s1bench.schema import clef_option_order
from s1bench.tokens import render

STYLE = {"reach": 0, "via": 0, "hub": 0, "none": 0}

# Nodes used by every fixture: 0-3 hubs, 4 the target station. Codes chosen so the sort order is
# not the list order.
NODES = [
    {"code": "mtl", "name": "Laval hub", "kind": "hub"},
    {"code": "pqr", "name": "Lévis hub", "kind": "hub"},
    {"code": "abc", "name": "Alma hub", "kind": "hub"},
    {"code": "zed", "name": "Matane hub", "kind": "hub"},
    {"code": "stn", "name": "Station Lac-des-Aulnes", "kind": "station"},
]


def lane(lid: str, a: int, b: int, transit: int, departures: list[int] | None = None) -> dict[str, Any]:
    return {"id": lid, "from": a, "to": b, "transit": transit, "departures": departures, "carrier": "Boréal"}


def closure(lid: str, start: int, end: int) -> dict[str, Any]:
    return {"lane": lid, "start": start, "end": end, "reason": "roadwork"}


def world(lanes: list[dict[str, Any]], kinds: tuple[str, ...] = ("reach",), **fields: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "network": "Réseau Fleuve-Est",
        "nodes": copy.deepcopy(NODES),
        "lanes": lanes,
        "closures": [],
        "origin": 0,
        "ready": 480,
        "target": 4,
        "deadline": 600,
        "via_hubs": [],
        "origins": [],
        "questions": [{"qid": k, "kind": k} for k in kinds],
        "style": STYLE,
    }
    base.update(fields)
    return base


def test_smallest_case_margin_zero_is_on_time():
    # One lane L01 Laval -> station, 60 min, any time. Ready 08:00 (480): arrives 540 (09:00).
    # deadline 540: margin exactly 0 -> true (inclusive). deadline 539 -> false.
    lanes = [lane("L01", 0, 4, 60)]
    assert GENERATOR.solve(world(lanes, deadline=540)) == {"reach": True}
    assert GENERATOR.solve(world(lanes, deadline=539)) == {"reach": False}


def test_unreachable_target_is_false():
    # Only lane runs station -> Laval: nothing leaves the origin toward the station.
    assert GENERATOR.solve(world([lane("L01", 4, 0, 30)], deadline=1400)) == {"reach": False}


def closure_world(c_start: int, c_end: int, deadline: int) -> dict[str, Any]:
    # Short route 0 -L01 30-> 1 -L02 30-> 4 (60 min driving); long route 0 -L03 50-> 2 -L04 40-> 4
    # (90 min driving, no closures). Ready 480.
    lanes = [lane("L01", 0, 1, 30), lane("L02", 1, 4, 30), lane("L03", 0, 2, 50), lane("L04", 2, 4, 40)]
    return world(lanes, closures=[closure("L02", c_start, c_end)], deadline=deadline)


def test_closure_on_shortest_path_and_end_minute_open():
    # L02 closed [500, 560): load reaches Lévis at 510, inside the closure, waits until the end
    # minute 560 (open again) -> arrives 590. Long route: 530 at Alma, 570 at the station.
    # EA = 570. Deadline 575 -> true; deadline 560 -> false, and ignoring the closure (540) would
    # say true, so shortest_path_closed fires.
    w = closure_world(500, 560, 575)
    assert arrival(w, 0, 480, 4) == 570
    assert GENERATOR.solve(w) == {"reach": True}
    w = closure_world(500, 560, 560)
    assert GENERATOR.solve(w) == {"reach": False}
    assert "shortest_path_closed" in analyse(w)["traps"]


def test_closure_that_ends_in_time():
    # L02 closed [450, 510): it reopens exactly at 510, when the load reaches Lévis (end minute is
    # open) -> departs 510, arrives 540. Deadline 545 -> true. Treating L02 as dead all day would
    # leave only the 570 route -> false, so closure_ends_in_time fires.
    w = closure_world(450, 510, 545)
    assert arrival(w, 0, 480, 4) == 540
    assert GENERATOR.solve(w) == {"reach": True}
    assert "closure_ends_in_time" in analyse(w)["traps"]


def test_closure_start_minute_is_closed():
    # L02 closed [510, 600): the load is ready at Lévis at 510, the first closed minute, so it
    # would wait to 600 (arrive 630). The long route arrives 570 -> EA 570.
    assert arrival(closure_world(510, 600, 600), 0, 480, 4) == 570


def timetable_world(
    l02_departures: list[int], closures: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    # L01 0->1 30 min at 08:20 (500) or 09:20 (560); L02 1->4 20 min on a timetable; L03 0->4 90 min
    # any time (arrives 570).
    lanes = [lane("L01", 0, 1, 30, [500, 560]), lane("L02", 1, 4, 20, l02_departures), lane("L03", 0, 4, 90)]
    return world(lanes, closures=closures or [], deadline=560)


def test_departure_waits_and_inclusive_catch():
    # Ready 480: waits for L01 at 500, at Lévis 530; L02 departs at 530 (ready exactly at a departure
    # minute catches it) -> 550. EA 550 <= 560 -> true.
    w = timetable_world([530, 600])
    assert arrival(w, 0, 480, 4) == 550
    assert GENERATOR.solve(w) == {"reach": True}
    # L02 first at 531: the load waits one minute -> 551.
    assert arrival(timetable_world([531, 600]), 0, 480, 4) == 551
    # L02 only at 529 and 600: 529 is gone, wait to 600 -> 620; direct L03 570. EA 570 > 560 -> false,
    # and ignoring timetables (480+30+20 = 530) would say true: departure_wait fires.
    w = timetable_world([529, 600])
    assert arrival(w, 0, 480, 4) == 570
    assert GENERATOR.solve(w) == {"reach": False}
    assert "departure_wait" in analyse(w)["traps"]


def test_closure_cancels_a_scheduled_departure():
    # L02 timetable 530 and 600 with L02 closed [530, 540): the 530 departure is cancelled, next
    # allowed is 600 -> 620; direct route 570 is earliest. With the closure [520, 530) instead the
    # 530 departure is allowed (end minute open) -> 550.
    assert arrival(timetable_world([530, 600], [closure("L02", 530, 540)]), 0, 480, 4) == 570
    assert arrival(timetable_world([530, 600], [closure("L02", 520, 530)]), 0, 480, 4) == 550


def via_world() -> dict[str, Any]:
    # via Lévis (1, code pqr): 0->1 20 (500), 1->4 20 (520).
    # via Alma (2, code abc):  0->2 10 (490), 2->4 30 (520). Tie with Lévis at 520.
    # via Matane (3, code zed): the only way in is 0->4 5 (485) then 4->3 5, which passes through the
    #   target first, so the first leg is not allowed; Matane is unreachable for via (without that
    #   rule it would be 490, then 3->4 10 = 500, the best).
    lanes = [
        lane("L01", 0, 1, 20),
        lane("L02", 1, 4, 20),
        lane("L03", 0, 2, 10),
        lane("L04", 2, 4, 30),
        lane("L05", 0, 4, 5),
        lane("L06", 4, 3, 5),
        lane("L07", 3, 4, 10),
    ]
    return world(lanes, kinds=("via",), via_hubs=[1, 3, 2])


def test_via_tie_breaks_on_sorted_code_and_first_leg_avoids_target():
    # Lévis and Alma both 520 -> tie broken by the code sorting first: "abc" (Alma), although Lévis
    # is listed first. Matane is unreachable (first leg may not pass through the target).
    assert GENERATOR.solve(via_world()) == {"via": "abc"}
    w = via_world()
    w["nodes"][2]["code"] = "xyz"  # Alma now sorts after Lévis (pqr)
    assert GENERATOR.solve(w) == {"via": "pqr"}


def test_via_none_when_no_hub_reaches():
    # Nothing enters any of the hubs 1-3 from Laval; they only have lanes to the station.
    lanes = [lane("L01", 0, 4, 30), lane("L02", 1, 4, 10), lane("L03", 2, 4, 10), lane("L04", 3, 4, 10)]
    w = world(lanes, kinds=("reach", "via"), via_hubs=[1, 2, 3], deadline=510)
    assert GENERATOR.solve(w) == {"reach": True, "via": "none"}


def test_hub_is_earliest_arrival_not_shortest_trip():
    # Lévis (pqr) ready 08:00, L01 100 min -> 580. Alma (abc) ready 09:20 (560), L02 30 min -> 590
    # (shorter trip, later arrival). Matane (zed) ready 07:00, no lane out -> unreachable.
    # Gold pqr. With Alma ready 540 instead it arrives 570 -> abc.
    lanes = [lane("L01", 1, 4, 100), lane("L02", 2, 4, 30)]
    origins = [{"node": 1, "ready": 480}, {"node": 2, "ready": 560}, {"node": 3, "ready": 420}]
    w = world(lanes, kinds=("hub",), origins=origins)
    assert GENERATOR.solve(w) == {"hub": "pqr"}
    w["origins"][1]["ready"] = 540
    assert GENERATOR.solve(w) == {"hub": "abc"}
    # none: Alma's only departure (10:00) is gone when its load is ready at 10:30, Lévis has no lane.
    w["lanes"] = [lane("L02", 2, 4, 30, [600])]
    w["origins"] = [{"node": 1, "ready": 480}, {"node": 2, "ready": 630}, {"node": 3, "ready": 420}]
    assert GENERATOR.solve(w) == {"hub": "none"}


def test_solve_does_not_mutate_world():
    w = via_world()
    before = copy.deepcopy(w)
    GENERATOR.solve(w)
    analyse(w)
    assert w == before


# --------------------------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------------------------

FAIR_ONLY = ("Driving", "driving", "before the deadline", "after the deadline", "no unlisted route")


def _worlds(n: int = 60):
    gen = get_generator("network_reach")
    for index in range(n):
        yield gen.sample_world(gen.world_rng(21, index), index), gen.cases_for_world(21, index)


def test_registered_and_both_regimes():
    gen = get_generator("G07")
    assert gen is GENERATOR
    cases = gen.cases_for_world(seed=2, index=0)
    assert [c.regime for c in cases] == ["fair", "stress"]
    assert cases[0].meta.category == "G07_network_reach"


def test_fair_has_precomputed_facts_and_stress_does_not():
    for w, (fair, stress) in _worlds():
        fair_text, stress_text = render(fair.request["state"]), render(stress.request["state"])
        kinds = {q["kind"] for q in w["questions"]}
        if "reach" in kinds:
            ea = arrival(w, w["origin"], w["ready"], w["target"])
            if ea is not None:
                assert hhmm(ea) in fair_text  # the earliest arrival is listed, precomputed
                margin = w["deadline"] - ea
                assert ("exactly at the deadline" if margin == 0 else f"{abs(margin)} min") in fair_text
        for lane_ in w["lanes"]:
            assert lane_["id"] in stress_text  # stress lists every raw lane
        for phrase in FAIR_ONLY:
            assert phrase not in stress_text, (stress.id, phrase)
        assert not re.search(r"closed \d\d:\d\d-\d\d:\d\d:", stress_text)


def test_question_ids_and_options_match_documentation():
    for w, (fair, stress) in _worlds():
        assert fair.request["questions"] == stress.request["questions"]
        assert set(fair.questions) == {q["qid"] for q in w["questions"]} <= {"reach", "via", "hub"}
        codes = [n["code"] for n in w["nodes"]]
        for qid, question in fair.questions.items():
            if qid == "via":
                assert question["type"] == "choice"
                assert set(question["criteria"]) == {codes[h] for h in w["via_hubs"]} | {"none"}
            elif qid == "hub":
                assert question["type"] == "choice"
                assert set(question["criteria"]) == {codes[o["node"]] for o in w["origins"]} | {"none"}
            else:
                assert question["type"] == "noul"
            assert len(question["instructions"].split()) <= 25


def test_gold_not_always_first_and_controls_present():
    ranks: list[int] = []
    controls = 0
    total = 0
    for _, (fair, stress) in _worlds(120):
        total += 1
        controls += fair.meta.control
        assert fair.meta.traps == stress.meta.traps
        assert fair.meta.control == (not fair.meta.traps)
        if fair.meta.control:
            assert all(t.startswith("shape:") for t in fair.meta.tags)
        for qid, gold in fair.gold.items():
            question = fair.questions[qid]
            if question["type"] == "choice":
                ranks.append(clef_option_order(question).index(str(gold.answer)))
    assert len(set(ranks)) >= 4
    assert sum(r == 0 for r in ranks) < 0.5 * len(ranks)
    assert controls >= 0.25 * total


def test_explain_is_one_line():
    for w, _ in _worlds(20):
        text = GENERATOR.explain(w)
        assert text and "\n" not in text
