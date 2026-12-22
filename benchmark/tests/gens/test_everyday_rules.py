"""G26 `everyday_rules`: hand-worked gold fixtures and rendering checks.

Spec: specs/families/everyday_rules.md.
"""

from __future__ import annotations

import copy
import datetime as dt
import random
from typing import Any

import pytest

from s1bench.canon import dumps_compact
from s1bench.gens import get_generator
from s1bench.gens.g26_everyday_rules import _fired, _holidays, _long_date
from s1bench.schema import clef_option_order

GEN = get_generator("everyday_rules")
SURFACE = {"seed": 12345}


def panel(kind: str, days: list[int], start: str, end: str, **over: Any) -> dict[str, Any]:
    p: dict[str, Any] = {
        "kind": kind,
        "days": days,
        "start": start,
        "end": end,
        "season": None,
        "zone": None,
        "max_min": None,
    }
    p.update(over)
    return p


def parking(date: str, time: str, stay: int, panels: list[dict[str, Any]], **over: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "street": "rue Masson",
        "time": time,
        "stay_min": stay,
        "permit_zone": None,
        "snow_operation": False,
        "panels": panels,
    }
    data.update(over)
    return {"kind": "parking", "date": date, "holidays": [], "data": data, "surface": SURFACE}


MON_FRI = [0, 1, 2, 3, 4]
EVERY = list(range(7))
SPRING_FALL = {"from": "04-01", "to": "12-01"}
WINTER = {"from": "12-01", "to": "04-01"}


def run(n: int, depart: str, travel: int) -> dict[str, Any]:
    return {"run": n, "depart": depart, "travel_min": travel}


def transit(date: str, deadline: str, query: str, options: dict[str, int | None]) -> dict[str, Any]:
    return {
        "kind": "transit",
        "date": date,
        "holidays": _holidays(int(date[:4])),
        "data": {
            "carrier": "Autobus Rive-Boisée",
            "line": "47",
            "stop": "Terminus Les Cèdres",
            "dest": "Métro Radisson-Est",
            "deadline": deadline,
            "query_time": query,
            "schedules": {
                "weekday": [
                    run(301, "07:00", 30),
                    run(302, "07:30", 30),
                    run(303, "08:00", 30),
                    run(304, "22:40", 30),
                ],
                "saturday": [run(401, "08:00", 30), run(402, "09:00", 30)],
                # 512 is an express: it departs later than 511 but arrives earlier
                "sunday": [
                    run(510, "07:40", 30),
                    run(511, "08:10", 35),
                    run(512, "08:20", 20),
                    run(513, "20:00", 30),
                ],
            },
            "options": options,
        },
        "surface": SURFACE,
    }


def store(sid: str, week: list[Any], holiday: list[str] | None) -> dict[str, Any]:
    return {"id": sid, "name": sid.replace("_", " ").title(), "week": week, "holiday": holiday}


WEEK_9_21 = [["09:00", "21:00"]] * 5 + [["09:00", "17:00"], ["10:00", "17:00"]]
DEP_7_23 = [["07:00", "23:00"]] * 7


def stores_world(
    date: str, time: str, stores: list[dict[str, Any]], ask: str, ask_time: str
) -> dict[str, Any]:
    return {
        "kind": "store",
        "date": date,
        "holidays": _holidays(int(date[:4])),
        "data": {
            "town": "Mont-Valin",
            "time": time,
            "stores": stores,
            "none_id": "none",
            "ask_store": ask,
            "ask_time": ask_time,
        },
        "surface": SURFACE,
    }


def item(iid: str, label: str, date: str, opened: str | None, open_days: int, grace: int) -> dict[str, Any]:
    return {
        "id": iid,
        "name": iid,
        "label": label,
        "date": date,
        "opened": opened,
        "open_days": open_days,
        "grace_days": grace,
    }


def food(date: str, items: list[dict[str, Any]], ask: str, ask_date: str) -> dict[str, Any]:
    return {
        "kind": "food",
        "date": date,
        "holidays": [],
        "data": {
            "household": "Verdun",
            "items": items,
            "none_id": "keep_all",
            "ask_item": ask,
            "ask_date": ask_date,
        },
        "surface": SURFACE,
    }


def ing(iid: str, unit: str, amount: int, pantry: int) -> dict[str, Any]:
    return {"id": iid, "name": iid, "unit": unit, "amount": amount, "pantry": pantry, "packages": [pantry]}


def recipe(base: int, target: int, ings: list[dict[str, Any]], ask: str, ask_s: int) -> dict[str, Any]:
    return {
        "kind": "recipe",
        "date": "2026-03-10",
        "holidays": [],
        "data": {
            "dish": "crêpes de la cabane",
            "base_servings": base,
            "target_servings": target,
            "ingredients": ings,
            "none_id": "none",
            "ask_ingredient": ask,
            "ask_servings": ask_s,
        },
        "surface": SURFACE,
    }


FIXTURES: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    (
        # Smallest feasible world, margin 0 on a time limit: Tuesday 2026-06-16 (weekday 1),
        # 10:00 for 120 min; "2 h max, 09:00-18:00 Mon-Fri" -> 120 stay minutes inside its
        # hours, not more than 120 -> allowed -> park true.
        "time_limit_exactly_at_limit",
        parking("2026-06-16", "10:00", 120, [panel("time_limit", MON_FRI, "09:00", "18:00", max_min=120)]),
        {"park": True},
    ),
    (
        # The same 120-minute stay under a 90-minute limit: 120 > 90 -> forbidden -> park false.
        "time_limit_exceeded",
        parking("2026-06-16", "10:00", 120, [panel("time_limit", MON_FRI, "09:00", "18:00", max_min=90)]),
        {"park": False},
    ),
    (
        # End time excluded: no parking 07:00-09:00 Mon-Fri, arrive 09:00 Tuesday for 30 min ->
        # stay minutes 540..569 are all >= the end minute 540 -> n = 0 -> park true.
        "no_parking_ends_as_stay_starts",
        parking("2026-06-16", "09:00", 30, [panel("no_parking", MON_FRI, "07:00", "09:00")]),
        {"park": True},
    ),
    (
        # Arrive 08:45 for 30 min: minutes 525..539 (15 of them) fall before 09:00 -> forbidden.
        "no_parking_overlaps_by_15",
        parking("2026-06-16", "08:45", 30, [panel("no_parking", MON_FRI, "07:00", "09:00")]),
        {"park": False},
    ),
    (
        # Season ends included: permit panel zone 160, 19:00-23:00 every day, Apr 1 - Dec 1.
        # 2027-12-01 is the last day of the season -> in force; driver holds zone 146 -> forbidden.
        "season_last_day_included",
        parking(
            "2027-12-01",
            "19:15",
            180,
            [panel("permit_only", EVERY, "19:00", "23:00", season=SPRING_FALL, zone=160)],
            permit_zone=146,
        ),
        {"park": False},
    ),
    (
        # One day later (2027-12-02) the season is over -> no panel in force -> park true.
        "season_over_next_day",
        parking(
            "2027-12-02",
            "19:15",
            180,
            [panel("permit_only", EVERY, "19:00", "23:00", season=SPRING_FALL, zone=160)],
            permit_zone=146,
        ),
        {"park": True},
    ),
    (
        # Wrapping season Dec 1 - Apr 1: 2026-01-15 ("01-15" <= "04-01") is inside, so the snow
        # panel (07:00-19:00 every day) is in force, but no operation is under way -> it forbids
        # nothing. Thursday (weekday 3) no-stopping 16:00-18:00 misses the 12:00-13:00 stay ->
        # park true.
        "snow_panel_without_operation",
        parking(
            "2026-01-15",
            "12:00",
            60,
            [
                panel("snow_removal", EVERY, "07:00", "19:00", season=WINTER),
                panel("no_stopping", MON_FRI, "16:00", "18:00"),
            ],
        ),
        {"park": True},
    ),
    (
        # Permissive under restrictive: Tuesday 11:30 for 90 min; panel 1 "no parking 07:00-19:00
        # Tue" is in force (90 min) -> forbidden, even though panel 2 (zone 307 permit holders,
        # and the driver holds zone 307) is satisfied. All panels apply -> park false.
        "permit_panel_does_not_cancel_no_parking",
        parking(
            "2026-06-16",
            "11:30",
            90,
            [
                panel("no_parking", [1], "07:00", "19:00"),
                panel("permit_only", EVERY, "09:00", "17:00", zone=307),
            ],
            permit_zone=307,
        ),
        {"park": False},
    ),
    (
        # Transit on a holiday: 2026-01-01 (Thursday) is New Year's Day -> Sunday schedule.
        # Deadline 08:40: 510 arrives 08:10, 511 arrives 08:45 (late), express 512 departs 08:20
        # and arrives 08:40 = deadline (on time) -> latest departure on time is 512 -> "k512".
        # Last Sunday departure 20:00; query 20:00 -> departing exactly then counts -> late true.
        "holiday_sunday_schedule_tie_at_deadline",
        transit("2026-01-01", "08:40", "20:00", {"k303": 303, "k510": 510, "k512": 512, "none": None}),
        {"trip": "k512", "late": True},
    ),
    (
        # Same holiday, deadline 08:05: earliest Sunday arrival is 08:10 -> no run -> "none"
        # (weekday run 302 would arrive 08:00). Query 20:01 is after the last Sunday run -> false.
        "holiday_no_run_in_time",
        transit("2026-01-01", "08:05", "20:01", {"k302": 302, "k510": 510, "k511": 511, "none": None}),
        {"trip": "none", "late": False},
    ),
    (
        # Plain Thursday 2026-01-08 -> weekday schedule; deadline 08:05: 302 arrives 08:00, 303
        # arrives 08:30 -> 302 -> "t302". Last weekday run 22:40 >= 22:00 -> late true.
        "weekday_schedule",
        transit("2026-01-08", "08:05", "22:00", {"t301": 301, "t302": 302, "t303": 303, "no_trip": None}),
        {"trip": "t302", "late": True},
    ),
    (
        # Store on Fête nationale 2026-06-24 (Wednesday, a holiday): the grocery's holiday hours
        # are null (closed all day) although Wednesday is 09:00-21:00; the dépanneur's holiday
        # hours 08:00-22:00 contain 21:30 -> "depanneur". Grocery at 12:00 that day -> closed.
        "holiday_closes_grocery",
        stores_world(
            "2026-06-24",
            "21:30",
            [store("grocery", WEEK_9_21, None), store("depanneur", DEP_7_23, ["08:00", "22:00"])],
            "grocery",
            "12:00",
        ),
        {"store": "depanneur", "open": False},
    ),
    (
        # Plain Tuesday 2026-06-23: at 21:00 the grocery has just closed (09:00-21:00, closing
        # minute excluded) and the dépanneur is open 07:00-23:00 -> "depanneur". The dépanneur
        # at exactly 23:00 -> closed -> open false.
        "closing_minute_excluded",
        stores_world(
            "2026-06-23",
            "21:00",
            [store("grocery", WEEK_9_21, None), store("depanneur", DEP_7_23, ["08:00", "22:00"])],
            "depanneur",
            "23:00",
        ),
        {"store": "depanneur", "open": False},
    ),
    (
        # No store open: Labour Day 2026-09-07 at 07:30; grocery closed on holidays, dépanneur
        # holiday hours start 08:00 -> "none". Grocery is asked at its opening minute on the
        # same (holiday) date -> closed all day -> false.
        "nobody_open_early_on_labour_day",
        stores_world(
            "2026-09-07",
            "07:30",
            [store("grocery", WEEK_9_21, None), store("depanneur", DEP_7_23, ["08:00", "22:00"])],
            "grocery",
            "09:00",
        ),
        {"store": "none", "open": False},
    ),
    (
        # Food, today 2026-05-10. Yogurt best-before 05-07, unopened, grace 7 -> usable through
        # 05-14 -> fine. Formula expiry 05-10 = today -> still fine. Ham opened 05-07, use within
        # 3 days -> day 3 = today -> fine. Milk opened 05-05, 4 days -> day 5 > 4 -> toss "milk".
        # Ask: formula on 05-11 -> past its expiry -> false.
        "expiry_day_and_grace",
        food(
            "2026-05-10",
            [
                item("yogurt", "best_before", "2026-05-07", None, 5, 7),
                item("formula", "expiry", "2026-05-10", None, 2, 0),
                item("ham", "best_before", "2026-05-20", "2026-05-07", 3, 2),
                item("milk", "best_before", "2026-05-30", "2026-05-05", 4, 5),
            ],
            "formula",
            "2026-05-11",
        ),
        {"toss": "milk", "ok": False},
    ),
    (
        # Opened best-before past its printed date but inside its opened life: cheddar printed
        # 05-08, opened 05-01, use within 21 days -> on 05-10 day 9 -> fine; nothing else fails
        # -> "keep_all". Ask yogurt on 05-14 (best-before 05-07 + grace 7 = 05-14) -> true.
        "opened_life_replaces_best_before",
        food(
            "2026-05-10",
            [
                item("cheddar", "best_before", "2026-05-08", "2026-05-01", 21, 21),
                item("yogurt", "best_before", "2026-05-07", None, 5, 7),
                item("formula", "expiry", "2026-06-01", None, 2, 0),
            ],
            "yogurt",
            "2026-05-14",
        ),
        {"toss": "keep_all", "ok": True},
    ),
    (
        # Recipe makes 4, planned 10: flour 200 g -> 500 g, have 500 (exactly equal) -> enough;
        # milk 300 ml -> 750 ml, have 700 -> short; eggs 4 -> 10, have 12 -> enough -> "milk".
        # Ask eggs for 12 servings: 4 * 12 / 4 = 12, have 12 -> enough (margin 0) -> true.
        "recipe_exact_equality",
        recipe(
            4,
            10,
            [ing("flour", "g", 200, 500), ing("milk", "ml", 300, 700), ing("eggs", "each", 4, 12)],
            "eggs",
            12,
        ),
        {"short": "milk", "enough": True},
    ),
    (
        # Scaling down: makes 8, planned 2: butter 160 g -> 40 g, have 50 -> enough (the unscaled
        # 160 g would look short); sugar 80 -> 20, have 20 -> enough -> "none". Ask butter for
        # 3 servings: 160 * 3 / 8 = 60 > 50 -> false.
        "recipe_scaled_down",
        recipe(
            8,
            2,
            [ing("butter", "g", 160, 50), ing("sugar", "g", 80, 20), ing("oats", "g", 320, 100)],
            "butter",
            3,
        ),
        {"short": "none", "enough": False},
    ),
]


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_gold(name, w, expected):
    assert GEN.solve(copy.deepcopy(w)) == expected


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_renders_both_regimes(name, w, expected):
    fair = GEN.render(w, "fair", random.Random(0))
    stress = GEN.render(w, "stress", random.Random(1))
    assert set(fair.request["questions"]) == set(expected)
    assert fair.request["questions"] == stress.request["questions"]


def test_fixture_traps():
    by_name = {name: w for name, w, _ in FIXTURES}
    assert _fired(by_name["permit_panel_does_not_cancel_no_parking"]) == [
        "permissive_panel_under_restrictive"
    ]
    assert _fired(by_name["season_over_next_day"]) == ["seasonal_range"]
    assert _fired(by_name["season_last_day_included"]) == []
    assert _fired(by_name["holiday_no_run_in_time"]) == ["holiday_hours"]
    assert _fired(by_name["weekday_schedule"]) == []
    assert _fired(by_name["holiday_closes_grocery"]) == ["holiday_hours"]
    # the cheddar is past its printed date but usable; a hard-date reader would toss it
    assert _fired(by_name["opened_life_replaces_best_before"]) == ["best_before_not_safety"]
    # the unscaled 160 g of butter looks short to a reader who does not scale
    assert _fired(by_name["recipe_scaled_down"]) == ["recipe_not_scaled"]


QUESTION_IDS = {
    "parking": {"park"},
    "transit": {"trip", "late"},
    "store": {"store", "open"},
    "food": {"toss", "ok"},
    "recipe": {"short", "enough"},
}
CHOICE_ID = {"transit": "trip", "store": "store", "food": "toss", "recipe": "short"}


def _text(state: Any) -> str:
    return state if isinstance(state, str) else dumps_compact(state)


def _fair_fact(world: dict[str, Any]) -> list[str]:
    """Precomputed facts the fair state must carry (and the stress state must not)."""
    kind, data = world["kind"], world["data"]
    facts = [] if kind == "recipe" else [_long_date(world["date"])]  # recipes are undated
    if kind == "parking":
        p = data["panels"][0]
        start = int(p["start"][:2]) * 60 + int(p["start"][3:])
        end = 1440 if p["end"] == "24:00" else int(p["end"][:2]) * 60 + int(p["end"][3:])
        a = int(data["time"][:2]) * 60 + int(data["time"][3:])
        n = max(0, min(a + data["stay_min"], end) - max(a, start))
        facts.append(f"{n}")
        facts.append("within")
    elif kind == "transit":
        r = data["schedules"]["sunday"][0]
        m = int(r["depart"][:2]) * 60 + int(r["depart"][3:]) + r["travel_min"]
        facts.append(f"{m // 60:02d}:{m % 60:02d}")
    elif kind == "recipe":
        i = data["ingredients"][0]
        unit = "" if i["unit"] == "each" else f" {i['unit']}"
        facts.append("needed")
        facts.append(f"{i['amount'] * data['target_servings'] // data['base_servings']}{unit}")
    elif kind == "food":
        facts.append("Asked date:")
    return facts


def test_renderings_match_spec():
    controls = {"fair": 0, "stress": 0}
    n = 0
    for index in range(150):
        cases = GEN.cases_for_world(seed=21, index=index)
        world = cases[0].provenance.world
        assert world is not None
        fair, stress = cases
        assert fair.regime == "fair" and stress.regime == "stress"
        kind = world["kind"]
        assert set(fair.questions) == QUESTION_IDS[kind]
        assert fair.questions == stress.questions  # same ids, wording and options
        if kind in CHOICE_ID:
            options = set(fair.questions[CHOICE_ID[kind]]["criteria"])
            if kind == "transit":
                assert options == set(world["data"]["options"])
            else:
                assert world["data"]["none_id"] in options
        fair_text, stress_text = _text(fair.request["state"]), _text(stress.request["state"])
        for fact in _fair_fact(world):
            assert fact in fair_text, (fair.id, fact)
        # stress gives raw dates: never today's weekday-qualified date
        assert _long_date(world["date"]) not in stress_text, stress.id
        if kind == "transit":
            assert "arrives" not in stress_text.lower()
        if kind == "recipe":
            assert "needed for" not in stress_text.lower() and "needed_for" not in stress_text
        if kind == "parking":
            for label in ("Minutes of your stay", "stay_minutes_within_hours", "Stay minutes within hours"):
                assert label not in stress_text, stress.id
        for case in cases:
            controls[case.regime] += case.meta.control
            assert case.meta.control == (not case.meta.traps)
            assert set(case.meta.traps) <= {
                "permissive_panel_under_restrictive",
                "seasonal_range",
                "holiday_hours",
                "best_before_not_safety",
                "recipe_not_scaled",
            }
            assert 1 <= case.meta.difficulty <= 5
            assert f"kind:{kind}" in case.meta.tags
        n += 1
    assert controls["fair"] / n >= 0.25 and controls["stress"] / n >= 0.25


def test_gold_not_always_first():
    ranks: dict[str, set[int]] = {k: set() for k in CHOICE_ID}
    for index in range(200):
        case = GEN.cases_for_world(seed=4, index=index)[0]
        world = case.provenance.world
        assert world is not None
        kind = world["kind"]
        if kind not in CHOICE_ID:
            continue
        q = case.questions[CHOICE_ID[kind]]
        order = clef_option_order(q)
        rank = order.index(str(case.gold[CHOICE_ID[kind]].answer))
        ranks[kind].add(0 if rank == 0 else 2 if rank == len(order) - 1 else 1)
    for kind, seen in ranks.items():
        assert seen == {0, 1, 2}, kind


def test_holiday_rules():
    days = {h["name"]: dt.date.fromisoformat(h["date"]) for h in _holidays(2026)}
    assert days["Labour Day"] == dt.date(2026, 9, 7)
    assert days["Thanksgiving"] == dt.date(2026, 10, 12)
    assert days["Journée nationale des patriotes"] == dt.date(2026, 5, 18)
    assert days["Good Friday"] == dt.date(2026, 4, 3)
    assert _holidays(2027)[1]["date"] == "2027-03-26"  # Good Friday 2027
