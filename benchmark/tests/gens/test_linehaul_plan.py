"""G05 linehaul_plan: hand-worked gold fixtures and rendering checks.

Times are minutes since Monday 00:00 (480 = Mon 08:00). transit(miles, mph) = miles * 60 / mph.
Each fixture derives its expected gold by hand in a comment.
"""

from __future__ import annotations

import copy
from typing import Any

from s1bench.gens import get_generator
from s1bench.gens.g05_linehaul_plan import CHOICE_QID, GENERATOR, fired_traps, mode_cost, money
from s1bench.schema import clef_option_order
from s1bench.tokens import render


def q(qid: str, kind: str | None = None, target: str | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"qid": qid, "kind": kind or qid}
    if target is not None:
        out["target"] = target
    return out


# --------------------------------------------------------------------------------------------
# mode
# --------------------------------------------------------------------------------------------


def opt(oid: str, mode: str, depart: int, miles: int, speed: int, handling: int, rate: int, **kw: Any):
    unit = "cwt" if mode == "ltl" else "mile"
    return {
        "id": oid,
        "mode": mode,
        "carrier": "Transports Boréal",
        "depart": depart,
        "miles": miles,
        "speed_mph": speed,
        "handling_min": handling,
        "rate_cents": rate,
        "rate_unit": unit,
        "min_cents": kw.get("min_cents", 0),
        "fixed_cents": kw.get("fixed_cents", 0),
    }


def mode_world(deadline: int) -> dict[str, Any]:
    return {
        "subtype": "mode",
        "weight_lb": 10000,
        "deadline": deadline,
        "options": [
            opt("oak", "ftl", 480, 300, 50, 60, 300),
            opt("birch", "ltl", 540, 400, 50, 600, 2000, min_cents=30000),
            opt("elm", "rail", 600, 360, 30, 360, 120, fixed_cents=40000),
        ],
        "questions": [q("mode"), q("time_birch", "time", "birch"), q("time_elm", "time", "elm")],
    }


def test_mode_cheapest_late_and_zero_margin():
    # oak  FTL : 300 mi * 300 c = 90,000; arrives 480 + 300*60/50 (360) + 60 = 900.
    # birch LTL: 10,000 lb = 100 cwt * 2,000 c = 200,000 (above the 30,000 minimum);
    #            arrives 540 + 480 + 600 = 1620.
    # elm rail : 360 mi * 120 c + 40,000 drayage = 83,200; arrives 600 + 360*60/30 (720) + 360 = 1680.
    # Deadline 1620: oak on time, birch exactly at the deadline (on time, margin 0), elm 60 min late.
    # Cheapest overall is elm (late) -> gold is the cheapest on-time option, oak (90,000 < 200,000).
    w = mode_world(1620)
    assert [mode_cost(w, o) for o in w["options"]] == [90000, 200000, 83200]
    assert GENERATOR.solve(w) == {"mode": "oak", "time_birch": True, "time_elm": False}
    # The deadline reader books elm; the fastest reader books oak (the gold), so only one trap fires.
    assert fired_traps(w) == ["cheapest_misses_deadline"]
    # One minute earlier, birch misses by 1 min.
    assert GENERATOR.solve(mode_world(1619)) == {"mode": "oak", "time_birch": False, "time_elm": False}


def test_mode_none_and_fastest_not_required():
    # Deadline 899: even oak (900) is 1 min late -> none; all three time nouls false.
    w = mode_world(899)
    assert GENERATOR.solve(w)["mode"] == "none"
    # Deadline 1700: all on time -> elm (83,200) is cheapest; the fastest reader books oak.
    w = mode_world(1700)
    assert GENERATOR.solve(w) == {"mode": "elm", "time_birch": True, "time_elm": True}
    assert fired_traps(w) == ["fastest_not_required"]


def test_mode_tie_breaks_on_arrival_then_id():
    # pine and fir: both FTL, 300 mi * 300 c = 90,000. pine arrives 480 + 360 + 60 = 900;
    # fir departs 540 -> 960. Equal cost: the earlier arrival wins -> pine (although fir sorts first).
    # rail (83,200, arrives 1680) is late for the deadline 1000.
    w = {
        "subtype": "mode",
        "weight_lb": 10000,
        "deadline": 1000,
        "options": [
            opt("pine", "ftl", 480, 300, 50, 60, 300),
            opt("fir", "ftl", 540, 300, 50, 60, 300),
            opt("elm", "rail", 600, 360, 30, 360, 120, fixed_cents=40000),
        ],
        "questions": [q("mode")],
    }
    assert GENERATOR.solve(w) == {"mode": "pine"}
    # Same departure: equal cost and equal arrival (900) -> the id that sorts first, fir.
    w["options"][1]["depart"] = 480
    assert GENERATOR.solve(w) == {"mode": "fir"}


def test_ltl_minimum_charge_applies():
    # 1,500 lb = 15 cwt * 2,000 c = 30,000, below the 45,000 minimum -> birch costs 45,000.
    # Deadline 1700: oak (900), birch (1620) and elm (1680) are all on time; oak costs 90,000 and
    # elm 83,200, so birch (45,000) is the cheapest.
    w = mode_world(1700)
    w["weight_lb"] = 1500
    w["options"][1]["min_cents"] = 45000
    assert mode_cost(w, w["options"][1]) == 45000
    assert GENERATOR.solve(w)["mode"] == "birch"


# --------------------------------------------------------------------------------------------
# consolidate
# --------------------------------------------------------------------------------------------


def cons_world(w2: int = 24000, deadline2: int = 800) -> dict[str, Any]:
    return {
        "subtype": "consolidate",
        "cap_lb": 44000,
        "positions": 26,
        "depart": 480,
        "speed_mph": 60,
        "leg_miles": [120, 90],
        "unload_min": 45,
        "loads": [
            {
                "ref": "BL-10001",
                "consignee": "x",
                "town": "Lévis",
                "weight_lb": 20000,
                "pallets": 12,
                "deadline": 600,
            },
            {
                "ref": "BL-10002",
                "consignee": "y",
                "town": "Alma",
                "weight_lb": w2,
                "pallets": 14,
                "deadline": deadline2,
            },
        ],
        "option_ids": {"consolidate": "merge", "split": "separate"},
        "questions": [q("plan"), q("fit"), q("first"), q("second")],
    }


def test_consolidate_exactly_at_every_limit():
    # Combined 44,000 lb = cap (fits), 26 pallets = positions (fits).
    # a1 = 480 + 120*60/60 = 600 = deadline 1 (margin 0, on time); a2 = 600 + 45 + 90 = 735 <= 800.
    # Everything holds -> consolidate ("merge").
    assert GENERATOR.solve(cons_world()) == {"plan": "merge", "fit": True, "first": True, "second": True}
    assert fired_traps(cons_world()) == []


def test_consolidate_split_on_hair_over_and_on_missed_deadline():
    # 100 lb over (44,100 > 44,000) -> does not fit -> split. 100 lb is within 3%, so the
    # capacity reader would consolidate: capacity_just_exceeded fires.
    w = cons_world(w2=24100)
    assert GENERATOR.solve(w) == {"plan": "separate", "fit": False, "first": True, "second": True}
    assert fired_traps(w) == ["capacity_just_exceeded"]
    # Fits, but the second drop (735) misses a 734 deadline by 1 min -> split; the deadline reader
    # would consolidate.
    w = cons_world(deadline2=734)
    assert GENERATOR.solve(w) == {"plan": "separate", "fit": True, "first": True, "second": False}
    assert fired_traps(w) == ["cheapest_misses_deadline"]


# --------------------------------------------------------------------------------------------
# dispatch
# --------------------------------------------------------------------------------------------


def dispatch_world(loaded: int = 20, deadline: int = 450) -> dict[str, Any]:
    return {
        "subtype": "dispatch",
        "positions": 24,
        "loaded": loaded,
        "threshold": 4,
        "deadline": deadline,
        "transfer_min": 30,
        "inbound": {"origin": "Joliette", "depart": 300, "miles": 100, "speed_mph": 50, "pallets": 5},
        "option_ids": {"now": "go", "wait": "hold"},
        "questions": [q("call"), q("arrival"), q("volume"), q("room")],
    }


def test_dispatch_threshold_met_exactly_through_the_space_cap():
    # space = 24 - 20 = 4; 5 inbound pallets -> room false, added = min(5, 4) = 4 >= threshold 4.
    # ready = 300 + 100*60/50 (120) + 30 = 450 = deadline (margin 0, in time). -> wait ("hold").
    w = dispatch_world()
    assert GENERATOR.solve(w) == {"call": "hold", "arrival": True, "volume": True, "room": False}
    # The capacity reader calls 5 pallets in 4 open positions "fits" (room): the trap fires.
    assert fired_traps(w) == ["capacity_just_exceeded"]


def test_dispatch_threshold_not_met_and_late_inbound():
    # space 3: added 3 < 4 -> dispatch now ("go"); the threshold reader would wait.
    # Overflow is 2 pallets (beyond the 1-pallet hair), so the capacity reader agrees.
    w = dispatch_world(loaded=21)
    assert GENERATOR.solve(w) == {"call": "go", "arrival": True, "volume": False, "room": False}
    assert fired_traps(w) == ["threshold_not_met"]
    # Deadline 449: ready 450 is 1 min late -> now, although the volume would be enough.
    w = dispatch_world(deadline=449)
    assert GENERATOR.solve(w)["call"] == "go"
    assert "cheapest_misses_deadline" in fired_traps(w)


# --------------------------------------------------------------------------------------------
# crossdock
# --------------------------------------------------------------------------------------------


def hub(hid: str, in_mi: int, out_mi: int, speed: int, door_open: int, doors: int, handling: int):
    return {
        "id": hid,
        "name": f"Centre {hid}",
        "in_miles": in_mi,
        "out_miles": out_mi,
        "speed_mph": speed,
        "door_open": door_open,
        "doors_free": doors,
        "handling_min": handling,
    }


def cross_world(needed: int = 2) -> dict[str, Any]:
    return {
        "subtype": "crossdock",
        "doors_needed": needed,
        "depart": 360,
        "deadline": 690,
        "hubs": [
            hub("cedar", 120, 60, 60, 540, 1, 60),
            hub("oak", 180, 120, 60, 0, 2, 30),
            hub("elm", 90, 135, 45, 300, 4, 90),
        ],
        "questions": [
            q("hub"),
            q("door_cedar", "door", "cedar"),
            q("time_oak", "time", "oak"),
            q("time_elm", "time", "elm"),
        ],
    }


def test_crossdock_door_wait_door_shortfall_and_exact_appointment():
    # cedar: arrive 360 + 120 = 480, door free 540 (wait 60), + 60 handling + 60 out -> final 660,
    #        but 1 free door < 2 needed -> does not qualify.
    # oak:   arrive 360 + 180 = 540, door free already, + 30 + 120 -> final 690; 2 doors = needed.
    # elm:   arrive 360 + 90*60/45 (120) = 480, + 90 + 135*60/45 (180) -> final 750; 4 doors.
    # Gold: oak (690 < 750). time_oak: 690 = appointment (on time); time_elm: 750 > 690 -> false.
    w = cross_world()
    assert GENERATOR.solve(w) == {"hub": "oak", "door_cedar": False, "time_oak": True, "time_elm": False}
    # The capacity reader takes cedar's single door as enough and picks cedar (660).
    assert fired_traps(w) == ["capacity_just_exceeded"]


def test_crossdock_none_when_no_hub_has_the_doors():
    # 5 doors needed; the most free is 4 -> none.
    w = cross_world(needed=5)
    assert GENERATOR.solve(w)["hub"] == "none"


# --------------------------------------------------------------------------------------------
# loading
# --------------------------------------------------------------------------------------------


def ship(ref: str, weight: int, cuft: int, rate: int) -> dict[str, Any]:
    return {"ref": ref, "weight_lb": weight, "cuft": cuft, "rate_cents": rate}


def load_world() -> dict[str, Any]:
    return {
        "subtype": "loading",
        "cap_lb": 40000,
        "cap_cuft": 3000,
        "shipments": [
            ship("PRO 1", 10000, 1000, 2000),  # revenue 100 cwt * 2,000 = 200,000
            ship("PRO 2", 15000, 1200, 1500),  # 150 * 1,500 = 225,000
            ship("PRO 3", 15000, 800, 3000),  # 150 * 3,000 = 450,000
            ship("PRO 4", 16000, 900, 2000),  # 160 * 2,000 = 320,000
        ],
        "candidates": [
            {"id": "aspen", "items": ["PRO 1", "PRO 2", "PRO 3"]},
            {"id": "oak", "items": ["PRO 2", "PRO 3", "PRO 4"]},
            {"id": "pine", "items": ["PRO 1", "PRO 3", "PRO 4"]},
        ],
        "questions": [q("load"), q("fit_aspen", "fit", "aspen"), q("fit_pine", "fit", "pine")],
    }


def test_loading_exactly_at_both_caps_beats_a_hair_over():
    # aspen: 40,000 lb = cap, 3,000 ft³ = cap -> fits; revenue 875,000.
    # oak:   46,000 lb (15% over) -> no; revenue 995,000.
    # pine:  41,000 lb (2.5% over) -> no; 2,700 ft³; revenue 970,000.
    # Gold: aspen. The capacity reader accepts pine (within 3%) and picks it: the trap fires.
    w = load_world()
    assert GENERATOR.solve(w) == {"load": "aspen", "fit_aspen": True, "fit_pine": False}
    assert fired_traps(w) == ["capacity_just_exceeded"]


def test_loading_revenue_tie_breaks_on_weight_and_none():
    # Make PRO 1 earn 225,000 (rate 2,250) and swap aspen for two equal-revenue candidates:
    # birch = PRO 1 + PRO 3: 25,000 lb, revenue 675,000; elm = PRO 2 + PRO 3: 30,000 lb, 675,000.
    # Both fit; equal revenue -> the lighter, birch.
    w = load_world()
    w["shipments"][0]["rate_cents"] = 2250
    w["candidates"] = [
        {"id": "elm", "items": ["PRO 2", "PRO 3"]},
        {"id": "birch", "items": ["PRO 1", "PRO 3"]},
    ]
    w["questions"] = [q("load")]
    assert GENERATOR.solve(w) == {"load": "birch"}
    # Smallest feasible case: a 25,000 lb cap still fits birch exactly, not elm.
    w["cap_lb"] = 25000
    assert GENERATOR.solve(w) == {"load": "birch"}
    w["cap_lb"] = 24900
    assert GENERATOR.solve(w) == {"load": "none"}


def test_solve_does_not_mutate_world():
    for w in (mode_world(1620), cons_world(), dispatch_world(), cross_world(), load_world()):
        before = copy.deepcopy(w)
        GENERATOR.solve(w)
        assert w == before


# --------------------------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------------------------

FAIR_ONLY = {
    "mode": ("versus deadline",),
    "consolidate": ("Combined weight", "consolidated arrival"),
    "dispatch": ("pallets that would fit", "open pallet positions"),
    "crossdock": ("arrives at hub", "versus appointment"),
    "loading": ("the limit",),
}
NOUL_KINDS = {
    "mode": {"time"},
    "consolidate": {"fit", "first", "second"},
    "dispatch": {"arrival", "volume", "room"},
    "crossdock": {"door", "time"},
    "loading": {"fit"},
}


def _worlds(n: int = 80):
    gen = get_generator("linehaul_plan")
    for index in range(n):
        yield gen.sample_world(gen.world_rng(21, index), index), gen.cases_for_world(21, index)


def test_registered_and_both_regimes():
    gen = get_generator("G05")
    assert gen is GENERATOR
    cases = gen.cases_for_world(seed=2, index=0)
    assert [c.regime for c in cases] == ["fair", "stress"]
    assert cases[0].meta.category == "G05_linehaul_plan"


def test_fair_has_precomputed_facts_and_stress_does_not():
    for w, (fair, stress) in _worlds():
        st = w["subtype"]
        fair_text, stress_text = render(fair.request["state"]), render(stress.request["state"])
        fair_low, stress_low = fair_text.lower(), stress_text.lower()
        for phrase in (p.lower() for p in FAIR_ONLY[st]):
            assert phrase.replace(" ", "_") in fair_low or phrase in fair_low, (fair.id, phrase)
            assert phrase not in stress_low and phrase.replace(" ", "_") not in stress_low, (
                stress.id,
                phrase,
            )
        if st == "mode":
            for o in w["options"]:
                assert money(mode_cost(w, o)) in fair_text
        # The boundary convention is stated in both regimes.
        for text in (fair_text, stress_text):
            assert any(word in text for word in ("exactly", "counts", "equal")), text


def test_question_ids_and_options_match_documentation():
    for w, (fair, stress) in _worlds():
        st = w["subtype"]
        assert fair.request["questions"] == stress.request["questions"]
        qids = list(fair.questions)
        assert qids[0] == CHOICE_QID[st]
        choice = fair.questions[qids[0]]
        assert choice["type"] == "choice"
        if st == "mode":
            expected = {o["id"] for o in w["options"]} | {"none"}
        elif st == "crossdock":
            expected = {h["id"] for h in w["hubs"]} | {"none"}
        elif st == "loading":
            expected = {c["id"] for c in w["candidates"]} | {"none"}
        else:
            expected = set(w["option_ids"].values())
        assert set(choice["criteria"]) == expected
        assert 1 <= len(qids) - 1 <= 3
        for qd in w["questions"][1:]:
            assert qd["kind"] in NOUL_KINDS[st]
            assert qd["qid"] == (f"{qd['kind']}_{qd['target']}" if "target" in qd else qd["kind"])
            assert fair.questions[qd["qid"]]["type"] == "noul"
            if "target" in qd:
                assert qd["target"] in fair.questions[qd["qid"]]["instructions"]
        for question in fair.questions.values():
            assert len(question["instructions"].split()) <= 25


def test_gold_not_always_first_and_controls_present():
    ranks: list[int] = []
    controls = 0
    total = 0
    for _, (fair, stress) in _worlds(150):
        total += 1
        controls += fair.meta.control
        assert fair.meta.traps == stress.meta.traps
        assert fair.meta.control == (not fair.meta.traps)
        if fair.meta.control:
            assert any(t.startswith("shape:") for t in fair.meta.tags)
        for qid, gold in fair.gold.items():
            question = fair.questions[qid]
            if question["type"] == "choice":
                ranks.append(clef_option_order(question).index(str(gold.answer)))
    assert len(set(ranks)) >= 4
    assert sum(r == 0 for r in ranks) < 0.5 * len(ranks)
    assert 0.25 * total <= controls <= 0.6 * total


def test_every_trap_fires_somewhere():
    seen: set[str] = set()
    for _, (fair, _stress) in _worlds(150):
        seen |= set(fair.meta.traps)
    assert seen == {
        "cheapest_misses_deadline",
        "fastest_not_required",
        "capacity_just_exceeded",
        "threshold_not_met",
    }


def test_explain_is_one_line():
    for w, _ in _worlds(25):
        text = GENERATOR.explain(w)
        assert text and "\n" not in text
