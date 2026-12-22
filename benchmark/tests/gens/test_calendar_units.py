"""G21 `calendar_units`: hand-worked gold fixtures and rendering checks (spec: specs/families/calendar_units.md)."""

from __future__ import annotations

import copy
import random
import re
from typing import Any

import pytest

from s1bench.canon import dumps_compact
from s1bench.gens import get_generator
from s1bench.gens.g21_calendar_units import fired_traps, last_valid
from s1bench.schema import clef_option_order

GEN = get_generator("calendar_units")
NAMES = {
    "store": "Boutique Saint-Roch",
    "customer": "Annie Lavoie",
    "product": "stand mixer",
    "carrier": "Colipont",
    "ref": "RMA-12345",
    "theme": 0,
}


def world(kind: str, params: dict[str, Any], candidates: dict[str, str] | None = None) -> dict[str, Any]:
    return {"kind": kind, "names": dict(NAMES), "params": params, "candidates": candidates, "q_style": 0}


def window(start: str, days: int, convention: str, request: str, candidates: dict[str, str] | None = None):
    params = {"event": "delivery", "start": start, "days": days, "convention": convention, "request": request}
    return world("window", params, candidates)


def month_end(
    start: str, months: int, convention: str, request: str, candidates: dict[str, str] | None = None
):
    params = {
        "plan": "warranty",
        "start": start,
        "months": months,
        "convention": convention,
        "request": request,
    }
    return world("month_end", params, candidates)


def business(
    start: str, bdays: int, holidays: list[str], request: str, candidates: dict[str, str] | None = None
):
    hols = [{"date": d, "name": "Journée du Fleuve"} for d in holidays]
    return world(
        "business", {"start": start, "bdays": bdays, "holidays": hols, "request": request}, candidates
    )


def timezone(deadline: str, d_off: int, submit: str, s_off: int):
    return world(
        "timezone",
        {
            "portal": "rebate portal",
            "place": "Vancouver",
            "deadline": {"local": deadline, "utc_offset_min": d_off, "zone": "Eastern", "abbr": "EST"},
            "submit": {"local": submit, "utc_offset_min": s_off, "zone": "Pacific", "abbr": "PST"},
        },
    )


def units(quantity: str, nominal: str, tol: str, tol_unit: str, measured: str, measured_unit: str):
    spec = {"length": "mm", "mass": "kg", "temperature": "C"}[quantity]
    return world(
        "units",
        {
            "quantity": quantity,
            "item": "bushing bore",
            "site": "Usine Drummond",
            "tool": "caliper",
            "spec_unit": spec,
            "nominal": nominal,
            "tol": tol,
            "tol_unit": tol_unit,
            "measured": measured,
            "measured_unit": measured_unit,
        },
    )


FIXTURES: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    (
        # Inclusive boundary, margin exactly 0: delivered 2027-03-01 (day 0), 30 days inclusive ->
        # L = 2027-03-31; request on day 30 = L -> inside. Latest candidate <= L is B (03-31).
        "window_inclusive_day_n",
        window(
            "2027-03-01",
            30,
            "inclusive",
            "2027-03-31",
            {"A": "2027-03-29", "B": "2027-03-31", "C": "2027-04-01", "D": "2027-04-03"},
        ),
        {"inside": True, "last": "B"},
    ),
    (
        # Same request under the exclusive convention: L = 03-01 + 29 = 2027-03-30, request day 30
        # is refused. Latest candidate <= 03-30 is P (03-30 itself; Q 03-31 is one day late).
        "window_exclusive_day_n",
        window(
            "2027-03-01",
            30,
            "exclusive",
            "2027-03-31",
            {"P": "2027-03-30", "Q": "2027-03-31", "R": "2027-03-25", "S": "2027-04-02"},
        ),
        {"inside": False, "last": "P"},
    ),
    (
        # Leap year: 2028-02-10 + 30 days. Feb 2028 has 29 days, so Feb 29 is day 19 and
        # L = 2028-03-11. Request 03-12 is day 31 -> outside (ignoring Feb 29 says day 30, inside).
        "window_across_feb_29",
        window("2028-02-10", 30, "inclusive", "2028-03-12"),
        {"inside": False},
    ),
    (
        # Month end into a leap February: 2028-01-31 + 1 month clamps to 2028-02-29 (inclusive), so
        # a claim on Feb 29 is covered; latest candidate <= Feb 29 is M.
        "month_end_jan31_leap",
        month_end(
            "2028-01-31",
            1,
            "inclusive",
            "2028-02-29",
            {"K": "2028-02-27", "L": "2028-02-28", "M": "2028-02-29", "N": "2028-03-01"},
        ),
        {"inside": True, "last": "M"},
    ),
    (
        # Feb 29 + 12 months = 2029-02-28 (clamped). Exclusive: L = 2029-02-27, so a claim on the
        # end date 2029-02-28 is not covered.
        "month_end_feb29_plus_year_exclusive",
        month_end("2028-02-29", 12, "exclusive", "2029-02-28"),
        {"inside": False},
    ),
    (
        # Aug 31 + 6 months = 2027-02-28 (non-leap clamp), inclusive. Claim 2027-03-01 is one day
        # after the end date -> outside.
        "month_end_aug31_plus_six",
        month_end("2026-08-31", 6, "inclusive", "2027-03-01"),
        {"inside": False},
    ),
    (
        # Business days with a Monday holiday: ordered Fri 2026-10-02 (not counted), Mon 10-05 is a
        # holiday, so Tue 10-06 = 1, Wed 10-07 = 2, Thu 10-08 = 3 = L. Delivered Thu 10-08 -> on
        # time (exactly on business day 3; ignoring the holiday would put L on Wed 10-07).
        "business_monday_holiday",
        business(
            "2026-10-02",
            3,
            ["2026-10-05"],
            "2026-10-08",
            {"W": "2026-10-06", "X": "2026-10-08", "Y": "2026-10-09", "Z": "2026-10-12"},
        ),
        {"inside": True, "last": "X"},
    ),
    (
        # Smallest feasible business case: K = 2, ordered Sat 2027-01-09, no holidays. Mon 01-11 = 1,
        # Tue 01-12 = 2 = L. Delivered Wed 01-13 = business day 3 -> late.
        "business_smallest_late",
        business("2027-01-09", 2, [], "2027-01-13"),
        {"inside": False},
    ),
    (
        # Time zones, margin exactly 0: deadline 2027-01-15 23:59 at UTC-05:00 = 01-16 04:59 UTC;
        # received 2027-01-15 20:59 at UTC-08:00 = 01-16 04:59 UTC. Equal instant counts -> inside.
        "timezone_exactly_at_deadline",
        timezone("2027-01-15T23:59", -300, "2027-01-15T20:59", -480),
        {"inside": True},
    ),
    (
        # Deadline 2027-07-10 17:00 at UTC-04:00 = 21:00 UTC; received 22:30 at UTC+02:00 = 20:30
        # UTC -> 30 minutes early, inside (the wall clocks 22:30 > 17:00 suggest late).
        "timezone_east_wall_clock_later",
        timezone("2027-07-10T17:00", -240, "2027-07-10T22:30", 120),
        {"inside": True},
    ),
    (
        # Length, deviation exactly the tolerance: tol 0.005 in = 0.127 mm; reading 1.0050 in =
        # 25.527 mm; deviation 25.527 - 25.40 = 0.127 mm = tolerance -> passes (equal passes).
        "units_length_at_tolerance",
        units("length", "25.40", "0.005", "in", "1.0050", "in"),
        {"pass": True},
    ),
    (
        # Mass: 44.35 lb x 0.45359237 = 20.1168216095 kg; deviation 0.1168216095 kg; tolerance
        # 0.25 lb = 0.1133980925 kg -> fails (reading the 0.25 as kg would pass it).
        "units_mass_lb_tolerance",
        units("mass", "20.000", "0.25", "lb", "44.35", "lb"),
        {"pass": False},
    ),
    (
        # Temperature: 46.40 F = (46.40 - 32) x 5/9 = 8.0 C; deviation 3.0 C; tolerance 5.4 F as a
        # difference = 3.0 C -> equal -> passes.
        "units_temperature_delta",
        units("temperature", "5.0", "5.4", "F", "46.40", "F"),
        {"pass": True},
    ),
]


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_gold(name, w, expected):
    assert GEN.solve(copy.deepcopy(w)) == expected


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_renders_both_regimes(name, w, expected):
    fair = GEN.render(w, "fair", random.Random(0))
    stress = GEN.render(w, "stress", random.Random(0))
    assert set(fair.request["questions"]) == set(expected)
    assert fair.request["questions"] == stress.request["questions"]
    for rendered in (fair, stress):
        assert rendered.control == (not rendered.traps)


def test_fixture_traps():
    by_name = {name: w for name, w, _ in FIXTURES}
    assert fired_traps(by_name["window_inclusive_day_n"], "fair") == ["inclusive_boundary"]
    assert "leap_day" in fired_traps(by_name["window_across_feb_29"], "stress")
    assert fired_traps(by_name["window_across_feb_29"], "fair") == []
    assert set(fired_traps(by_name["month_end_jan31_leap"], "stress")) == {"inclusive_boundary", "leap_day"}
    assert "holiday_monday" in fired_traps(by_name["business_monday_holiday"], "stress")
    assert fired_traps(by_name["business_smallest_late"], "stress") == []
    assert fired_traps(by_name["timezone_exactly_at_deadline"], "fair") == ["inclusive_boundary"]
    assert fired_traps(by_name["timezone_east_wall_clock_later"], "stress") == ["zone_offset"]
    assert fired_traps(by_name["units_mass_lb_tolerance"], "stress") == ["unit_tolerance"]
    assert fired_traps(by_name["units_mass_lb_tolerance"], "fair") == []
    assert "inclusive_boundary" in fired_traps(by_name["units_temperature_delta"], "fair")


def _text(state: Any) -> str:
    return state if isinstance(state, str) else dumps_compact(state)


FAIR_FACT = {
    "window": re.compile(r"The request came \d+ days after (delivery|purchase)"),
    "month_end": re.compile(r"Coverage end date under this rule"),
    "business": re.compile(r"delivered on business day \d+ after the order"),
    "timezone": re.compile(r"(\d+ minutes (before|after)|exactly at) the deadline"),
    "units": re.compile(r"Tolerance in (mm|kg|°C): ±"),
}
# per-option facts on fair candidates: "(day 29 after delivery)", "(business day 4 after the order)",
# "(2 days before the coverage end date)"
OPTION_FACT = r"|\((business )?day \d+ after|the coverage end date\)"
ANY_FACT = re.compile("|".join(p.pattern for p in FAIR_FACT.values()) + OPTION_FACT)


def test_renderings_match_spec():
    controls = {"fair": 0, "stress": 0}
    n = 0
    for index in range(150):
        fair, stress = GEN.cases_for_world(seed=21, index=index)
        w = fair.provenance.world
        assert w is not None
        assert fair.regime == "fair" and stress.regime == "stress"
        noul = "pass" if w["kind"] == "units" else "inside"
        expected = {noul} | ({"last"} if w["candidates"] is not None else set())
        assert set(fair.questions) == expected
        assert fair.questions == stress.questions
        assert FAIR_FACT[w["kind"]].search(_text(fair.request["state"])), fair.id
        assert not ANY_FACT.search(_text(stress.request["state"])), stress.id
        if w["candidates"] is not None:
            limit = last_valid(w)
            dates = sorted(w["candidates"].values())
            assert len(set(dates)) == 4
            assert dates[0] <= limit.isoformat() < dates[-1]
            assert set(fair.questions["last"]["criteria"]) == set(w["candidates"])
        for case in (fair, stress):
            controls[case.regime] += case.meta.control
            assert case.meta.control == (not case.meta.traps)
            assert 1 <= case.meta.difficulty <= 5
        n += 1
    assert controls["fair"] / n >= 0.25 and controls["stress"] / n >= 0.25


def test_gold_not_always_first():
    ranks = set()
    for index in range(80):
        case = GEN.cases_for_world(seed=4, index=index)[0]
        if "last" in case.questions:
            ranks.add(clef_option_order(case.questions["last"]).index(str(case.gold["last"].answer)))
    assert ranks == {0, 1, 2, 3}


def test_every_kind_appears():
    kinds = {GEN.sample_world(GEN.world_rng(2, i), i)["kind"] for i in range(20)}
    assert kinds == {"window", "month_end", "business", "timezone", "units"}
