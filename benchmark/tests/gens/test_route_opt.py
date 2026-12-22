"""G04 route_opt: hand-worked gold fixtures and rendering checks."""

from __future__ import annotations

import copy
import re
from typing import Any

from s1bench.gens import get_generator
from s1bench.gens.g04_route_opt import GENERATOR, analyse
from s1bench.schema import clef_option_order
from s1bench.tokens import render

STYLE = {"word": "plan", "best": 0, "back": 0, "slot": 0, "none": 0}


def stop(town: str, open_: int, close: int, service: int) -> dict[str, Any]:
    return {"town": town, "name": f"Client {town}", "open": open_, "close": close, "service": service}


def world(**fields: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "carrier": "Transports Boréal",
        "depot": "Dépôt Rive-Nord",
        "driver": "Luc",
        "symmetric": True,
        "add_on": None,
        "style": STYLE,
    }
    base.update(fields)
    return base


# Fixture A: the smallest case (3 stops, 3 plans), symmetric matrix, depart 08:00 (480).
# Edges: 0-1 10, 0-2 20, 0-3 15, 1-2 10, 1-3 25, 2-3 10. Service 10 everywhere.
SYM3 = [
    [0, 10, 20, 15],
    [10, 0, 10, 25],
    [20, 10, 0, 10],
    [15, 25, 10, 0],
]


def fixture_a(c_close: int = 520, shift_end: int = 555) -> dict[str, Any]:
    return world(
        depart=480,
        shift_end=shift_end,
        stops=[
            stop("Laval", 480, 600, 10),
            stop("Joliette", 480, 600, 10),
            stop("Mirabel", 480, c_close, 10),
        ],
        travel=SYM3,
        plans=[
            {"id": "oak", "order": [1, 2, 3]},
            {"id": "elm", "order": [3, 2, 1]},
            {"id": "pine", "order": [3, 1, 2]},
        ],
        questions=[
            {"qid": "best", "kind": "best"},
            {"qid": "back", "kind": "back", "plan": "oak"},
        ],
    )


def test_smallest_case_shortest_infeasible_and_zero_margin():
    # oak  1,2,3: Laval 490 (leave 500), Joliette 510 (520), Mirabel 530 > close 520 -> late;
    #             leave 540, back 555, total 75, infeasible.
    # elm  3,2,1: Mirabel 495 <= 520 (505), Joliette 515 (525), Laval 535 (545), back 555, total 75.
    # pine 3,1,2: Mirabel 495 (505), Laval 530 (540), Joliette 550 (560), back 580, total 100.
    # best = elm (75; oak ties on total but is infeasible). back(oak): 555 <= shift end 555 -> true
    # (a margin of exactly 0 is on time).
    assert GENERATOR.solve(fixture_a()) == {"best": "elm", "back": True}
    assert GENERATOR.solve(fixture_a(shift_end=554)) == {"best": "elm", "back": False}


def test_tie_breaks_on_sorted_id_and_close_is_inclusive():
    # Mirabel closes 530: oak now reaches it at exactly 530, which is on time (inclusive close).
    # oak and elm are both feasible at 75 min: a tie, broken by the id sorting first -> "elm"
    # (oak is listed first, so the rule is not "first listed").
    assert GENERATOR.solve(fixture_a(c_close=530))["best"] == "elm"
    renamed = fixture_a(c_close=530)
    renamed["plans"][0]["id"] = "alder"  # oak -> alder, which now sorts before elm
    renamed["questions"][1]["plan"] = "alder"
    assert GENERATOR.solve(renamed) == {"best": "alder", "back": True}


def test_no_feasible_plan_gives_none():
    # Mirabel closes 490: elm and pine reach it at 495, oak at 530; every plan is late -> none.
    # back(pine) with shift end 579: pine returns 580 -> false (pine is infeasible, still simulated).
    w = fixture_a(c_close=490, shift_end=579)
    w["questions"][1]["plan"] = "pine"
    assert GENERATOR.solve(w) == {"best": "none", "back": False}


def test_waiting_counts_in_total_and_return():
    # Every leg 10 min, service 10, depart 480. Joliette (node 2) opens 540.
    # birch 2,1,3: Joliette 490, waits to 540 (550), Laval 560 (570), Mirabel 580 (590), back 600: 120.
    # rowan 1,3,2: Laval 490 (500), Mirabel 510 (520), Joliette 530 waits to 540 (550), back 560: 80.
    # cedar 1,2,3: Laval 490 (500), Joliette 510 waits to 540 (550), Mirabel 560 (570), back 580: 100.
    # best = rowan. back(birch), shift end 590: 600 > 590 -> false (without the 50 min wait it
    # would look like 550).
    flat = [[0 if i == j else 10 for j in range(4)] for i in range(4)]
    w = world(
        depart=480,
        shift_end=590,
        stops=[stop("Laval", 480, 600, 10), stop("Joliette", 540, 600, 10), stop("Mirabel", 480, 600, 10)],
        travel=flat,
        plans=[
            {"id": "birch", "order": [2, 1, 3]},
            {"id": "rowan", "order": [1, 3, 2]},
            {"id": "cedar", "order": [1, 2, 3]},
        ],
        questions=[{"qid": "best", "kind": "best"}, {"qid": "back", "kind": "back", "plan": "birch"}],
    )
    assert GENERATOR.solve(w) == {"best": "rowan", "back": False}
    assert "waiting_for_window_opening" in analyse(w)["traps"]


def test_asymmetric_matrix_uses_driven_direction():
    # depart 600 (10:00), service 5, windows 600-720 everywhere. Row = from, column = to.
    # fir    1,2,3: 0->1 10 (610, 615), 1->2 10 (625, 630), 2->3 10 (640, 645), 3->0 10 -> back 655: 55.
    # spruce 3,2,1: 0->3 20 (620, 625), 3->2 30 (655, 660), 2->1 35 (695, 700), 1->0 25 -> back 725: 125.
    # larch  2,3,1: 0->2 30 (630, 635), 2->3 10 (645, 650), 3->1 20 (670, 675), 1->0 25 -> back 700: 100.
    # best = fir. back(spruce), shift end 724: 725 > 724 -> false.
    w = world(
        depart=600,
        shift_end=724,
        symmetric=False,
        stops=[stop("Granby", 600, 720, 5), stop("Magog", 600, 720, 5), stop("Sherbrooke", 600, 720, 5)],
        travel=[
            [0, 10, 30, 20],
            [25, 0, 10, 40],
            [15, 35, 0, 10],
            [10, 20, 30, 0],
        ],
        plans=[
            {"id": "spruce", "order": [3, 2, 1]},
            {"id": "fir", "order": [1, 2, 3]},
            {"id": "larch", "order": [2, 3, 1]},
        ],
        questions=[{"qid": "back", "kind": "back", "plan": "spruce"}, {"qid": "best", "kind": "best"}],
    )
    assert GENERATOR.solve(w) == {"back": False, "best": "fir"}


def fixture_slot(x_close: int = 520) -> dict[str, Any]:
    # Nodes: 0 depot, 1 Laval, 2 Joliette, 3 Mirabel, 4 add-on Rawdon. Stop legs all 10;
    # Rawdon: 0-4 20, 1-4 5, 2-4 5, 3-4 30. Depart 480, service 10 everywhere.
    travel = [[0 if i == j else 10 for j in range(5)] for i in range(5)]
    for other, minutes in ((0, 20), (1, 5), (2, 5), (3, 30)):
        travel[4][other] = travel[other][4] = minutes
    return world(
        depart=480,
        shift_end=700,
        stops=[stop("Laval", 480, 600, 10), stop("Joliette", 480, 600, 10), stop("Mirabel", 480, 560, 10)],
        travel=travel,
        plans=[
            {"id": "oak", "order": [1, 2, 3]},
            {"id": "elm", "order": [3, 2, 1]},
            {"id": "pine", "order": [2, 1, 3]},
        ],
        add_on={
            "town": "Rawdon",
            "name": "Client Rawdon",
            "open": 480,
            "close": x_close,
            "service": 10,
            "route": [1, 2, 3],
            "slots": [
                {"id": "quai", "pos": 0},
                {"id": "anse", "pos": 1},
                {"id": "val", "pos": 2},
                {"id": "rive", "pos": 3},
            ],
        },
        questions=[{"qid": "slot", "kind": "slot"}],
    )


def test_slot_insertion():
    # pos0 4,1,2,3: Rawdon 500 (510), Laval 515 (525), Joliette 535 (545), Mirabel 555 <= 560 (565),
    #               back 575: 95, feasible.
    # pos1 1,4,2,3: Laval 490 (500), Rawdon 505 <= 520 (515), Joliette 520 (530), Mirabel 540 (550),
    #               back 560: 80, feasible.
    # pos2 1,2,4,3: Laval 490 (500), Joliette 510 (520), Rawdon 525 > 520 late (535), Mirabel 565 late.
    # pos3 1,2,3,4: Rawdon reached 570 > 520, late.
    # slot = anse (pos 1, 80 min).
    assert GENERATOR.solve(fixture_slot()) == {"slot": "anse"}


def test_slot_none_when_every_position_breaks_a_window():
    # Rawdon closes 495: the earliest possible arrival is 500 (pos 0), so every position is late.
    assert GENERATOR.solve(fixture_slot(x_close=495)) == {"slot": "none"}


def test_solve_does_not_mutate_world():
    w = fixture_slot()
    before = copy.deepcopy(w)
    GENERATOR.solve(w)
    assert w == before


# --------------------------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------------------------

FAIR_ONLY_PHRASES = ("all windows met", "min late", "before shift end", "after shift end")


def _worlds(n: int = 60):
    gen = get_generator("route_opt")
    for index in range(n):
        yield gen.sample_world(gen.world_rng(21, index), index), gen.cases_for_world(21, index)


def test_registered_and_both_regimes():
    gen = get_generator("G04")
    assert gen is GENERATOR
    cases = gen.cases_for_world(seed=2, index=0)
    assert [c.regime for c in cases] == ["fair", "stress"]
    assert cases[0].meta.category == "G04_route_opt"


def test_fair_has_precomputed_facts_and_stress_does_not():
    for w, (fair, stress) in _worlds():
        a = analyse(w)
        fair_text, stress_text = render(fair.request["state"]), render(stress.request["state"])
        kinds = {q["kind"] for q in w["questions"]}
        for plan_id, sim in a["plans"].items():
            assert plan_id in fair_text and plan_id in stress_text
            assert str(sim["total"]) in fair_text
        if "slot" in kinds:
            for sim in a["q"]["slot"]["sims"].values():
                assert str(sim["total"]) in fair_text
        assert any(p in fair_text for p in ("all windows met", "min late"))
        for phrase in FAIR_ONLY_PHRASES:
            assert phrase not in stress_text, (stress.id, phrase)
        assert "total_min" not in stress_text
        assert not re.search(r"window closes \d", stress_text)


def test_question_ids_and_options_match_documentation():
    for w, (fair, stress) in _worlds():
        assert fair.request["questions"] == stress.request["questions"]
        assert set(fair.questions) == {q["qid"] for q in w["questions"]} <= {"best", "back", "slot"}
        plan_ids = {p["id"] for p in w["plans"]}
        for qid, question in fair.questions.items():
            if qid == "best":
                assert question["type"] == "choice"
                assert set(question["criteria"]) == plan_ids | {"none"}
            elif qid == "slot":
                assert question["type"] == "choice"
                assert set(question["criteria"]) == {s["id"] for s in w["add_on"]["slots"]} | {"none"}
            else:
                assert question["type"] == "noul"
                plan = next(q["plan"] for q in w["questions"] if q["kind"] == "back")
                assert plan in question["instructions"]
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
