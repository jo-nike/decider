"""G01 `cutoff`: hand-worked gold fixtures and rendering checks (spec: specs/families/cutoff.md)."""

from __future__ import annotations

import copy
import random
import re
from typing import Any

import pytest

from s1bench.canon import dumps_compact
from s1bench.gens import get_generator
from s1bench.gens.g01_cutoff import _traps

GEN = get_generator("cutoff")
EDT, EST, CDT, ADT, AST = -240, -300, -300, -180, -240


def world(**over: Any) -> dict[str, Any]:
    """A summer world at station LVO2 (EDT); fixtures override the fields that matter."""
    base: dict[str, Any] = {
        "network": "Colis Rive-Nord",
        "season": "summer",
        "station": {"code": "LVO2", "name": "Laval-Ouest", "zone": "Eastern", "utc_offset_min": EDT},
        "hub": {"code": "MCT", "name": "Moncton", "zone": "Atlantic", "utc_offset_min": ADT},
        "truck": {
            "id": "LH-4471",
            "carrier": "Transports Boréal",
            "trailer": "K12345",
            "door": 7,
            "parcels": 1200,
            "departed": "2026-07-14T09:00",
        },
        "asked": "inbound",
        "buffer_min": 0,
        "sorts": [
            {
                "label": "night sort",
                "start": "2026-07-14T23:30",
                "end": "2026-07-15T01:30",
                "utc_offset_min": EDT,
            }
        ],
        "arrival": {
            "kind": "eta",
            "time": "2026-07-14T23:00",
            "delay_min": 0,
            "zone": "Eastern",
            "utc_offset_min": EDT,
        },
        "distractor": None,
        "ask": {"outcome": False, "band": False},
        "option_ids": None,
        "q_style": 0,
    }
    base.update(over)
    return base


TWO_SORTS = [
    {"label": "night sort", "start": "2026-07-14T22:00", "end": "2026-07-14T23:30", "utc_offset_min": EDT},
    {"label": "pre-dawn sort", "start": "2026-07-15T01:00", "end": "2026-07-15T03:00", "utc_offset_min": EDT},
]
LETTERS = {"makes_sort": "B", "next_sort": "C", "misses_day": "A"}

FIXTURES: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    (
        # Boundary, margin exactly 0: ETA 23:15 EDT + 15-min buffer = ready 23:30 = inbound cutoff
        # 23:30. Equal is not a miss -> miss false; margin 0 is level 1 (-30..0).
        "margin_zero_with_buffer",
        world(
            buffer_min=15,
            arrival={
                "kind": "eta",
                "time": "2026-07-14T23:15",
                "delay_min": 0,
                "zone": "Eastern",
                "utc_offset_min": EDT,
            },
            ask={"outcome": False, "band": True},
        ),
        {"miss": False, "band": 1},
    ),
    (
        # Smallest feasible world (one sort, miss only): scheduled 23:40 EDT, 11 min ahead of
        # schedule -> 23:29; no buffer; inbound cutoff 23:30 -> margin -1 -> miss false.
        "one_minute_early_negative_delay",
        world(
            arrival={
                "kind": "scheduled",
                "time": "2026-07-14T23:40",
                "delay_min": -11,
                "zone": "Eastern",
                "utc_offset_min": EDT,
            },
        ),
        {"miss": False},
    ),
    (
        # Time zone: ETA 22:40 CDT (UTC-5) = 03:40 UTC = 23:40 EDT; inbound cutoff 23:30 EDT ->
        # margin +10 -> miss true, level 2 (1..30). Reading 22:40 as station time says "made it".
        "central_time_arrival",
        world(
            arrival={
                "kind": "eta",
                "time": "2026-07-14T22:40",
                "delay_min": 0,
                "zone": "Central",
                "utc_offset_min": CDT,
            },
            ask={"outcome": False, "band": True},
        ),
        {"miss": True, "band": 2},
    ),
    (
        # Midnight wrap on the sort cutoff: sort ends 2026-07-15 00:20 EDT; scheduled 23:50 EDT
        # Jul 14 running 45 min late -> 00:35 Jul 15 -> margin +15 -> miss true, level 2.
        "midnight_sort_cutoff",
        world(
            asked="sort",
            sorts=[
                {
                    "label": "night sort",
                    "start": "2026-07-14T22:30",
                    "end": "2026-07-15T00:20",
                    "utc_offset_min": EDT,
                }
            ],
            arrival={
                "kind": "scheduled",
                "time": "2026-07-14T23:50",
                "delay_min": 45,
                "zone": "Eastern",
                "utc_offset_min": EDT,
            },
            ask={"outcome": False, "band": True},
        ),
        {"miss": True, "band": 2},
    ),
    (
        # Tie at the second sort's inbound cutoff: ETA 02:00 ADT (UTC-3) Jul 15 = 01:00 EDT =
        # pre-dawn start 01:00 -> equal meets it -> next_sort ("C"). Asked inbound: margin vs
        # 22:00 = +180 -> miss true, level 4 (>= 91).
        "tie_at_second_sort",
        world(
            sorts=copy.deepcopy(TWO_SORTS),
            arrival={
                "kind": "eta",
                "time": "2026-07-15T02:00",
                "delay_min": 0,
                "zone": "Atlantic",
                "utc_offset_min": ADT,
            },
            ask={"outcome": True, "band": True},
            option_ids=dict(LETTERS),
        ),
        {"miss": True, "outcome": "C", "band": 4},
    ),
    (
        # One minute past both sorts: ETA 02:01 ADT = 01:01 EDT > pre-dawn start 01:00 ->
        # misses_day ("A"). Asked sort: night sort ends 23:30 -> margin +91 -> miss true, level 4
        # (91 is the first minute of level 4).
        "one_minute_past_both",
        world(
            asked="sort",
            sorts=copy.deepcopy(TWO_SORTS),
            arrival={
                "kind": "eta",
                "time": "2026-07-15T02:01",
                "delay_min": 0,
                "zone": "Atlantic",
                "utc_offset_min": ADT,
            },
            ask={"outcome": True, "band": True},
            option_ids=dict(LETTERS),
        ),
        {"miss": True, "outcome": "A", "band": 4},
    ),
    (
        # Makes the first sort exactly at its inbound cutoff: scheduled 21:20 EDT + 30 late = 21:50,
        # + 10 buffer = 22:00 = night start -> makes_sort ("B"). Asked sort: margin vs 23:30 =
        # -90 -> miss false, level 0.
        "makes_first_sort_on_the_minute",
        world(
            asked="sort",
            buffer_min=10,
            sorts=copy.deepcopy(TWO_SORTS),
            arrival={
                "kind": "scheduled",
                "time": "2026-07-14T21:20",
                "delay_min": 30,
                "zone": "Eastern",
                "utc_offset_min": EDT,
            },
            ask={"outcome": True, "band": True},
            option_ids=dict(LETTERS),
        ),
        {"miss": False, "outcome": "B", "band": 0},
    ),
    (
        # Winter offsets and the other cutoff: station EST (UTC-5), ETA 00:10 AST (UTC-4) Jan 10
        # = 04:10 UTC = 23:10 EST Jan 9. Asked sort, sort ends 01:00 EST Jan 10 -> margin -110 ->
        # miss false, level 0 (the inbound cutoff 23:00 would have been missed).
        "winter_atlantic_sort_cutoff",
        world(
            season="winter",
            station={"code": "BRS4", "name": "Brossard Sud", "zone": "Eastern", "utc_offset_min": EST},
            asked="sort",
            sorts=[
                {
                    "label": "night sort",
                    "start": "2026-01-09T23:00",
                    "end": "2026-01-10T01:00",
                    "utc_offset_min": EST,
                }
            ],
            arrival={
                "kind": "eta",
                "time": "2026-01-10T00:10",
                "delay_min": 0,
                "zone": "Atlantic",
                "utc_offset_min": AST,
            },
            ask={"outcome": False, "band": True},
        ),
        {"miss": False, "band": 0},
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
    assert _traps(by_name["central_time_arrival"])["timezone_mismatch"]
    # ready 00:35 and cutoff 00:20 share a date, so no time-of-day flip; the scheduled 23:50 flips
    assert not _traps(by_name["midnight_sort_cutoff"])["midnight_wrap"]
    assert _traps(by_name["midnight_sort_cutoff"])["distractor_time"]
    # ready 01:00 Jul 15 vs cutoff 22:00 Jul 14: by time of day alone it looks early
    assert _traps(by_name["tie_at_second_sort"])["midnight_wrap"]
    assert _traps(by_name["winter_atlantic_sort_cutoff"])["inbound_vs_sort_cutoff"]
    # the scheduled 23:40 without its -11 delay reads as a miss
    assert _traps(by_name["one_minute_early_negative_delay"])["distractor_time"]
    assert not _traps(by_name["margin_zero_with_buffer"])["timezone_mismatch"]


MARGIN_PHRASE = re.compile(r"(\d+ minutes (after|before)|exactly at) the (inbound|sort) cutoff")


def _text(state: Any) -> str:
    return state if isinstance(state, str) else dumps_compact(state)


def test_renderings_match_spec():
    controls = {"fair": 0, "stress": 0}
    n = 0
    for index in range(120):
        cases = GEN.cases_for_world(seed=21, index=index)
        world_ = cases[0].provenance.world
        assert world_ is not None
        fair, stress = cases
        assert fair.regime == "fair" and stress.regime == "stress"
        expected_ids = {"miss"} | ({"outcome"} if world_["ask"]["outcome"] else set())
        expected_ids |= {"band"} if world_["ask"]["band"] else set()
        assert set(fair.questions) == expected_ids
        assert fair.questions == stress.questions  # same ids, wording, options
        if world_["ask"]["outcome"]:
            assert set(fair.questions["outcome"]["criteria"]) == set(world_["option_ids"].values())
            assert len(world_["sorts"]) == 2
        # fair carries the precomputed margin against the asked cutoff; stress carries none
        margin = GEN.explain(world_)
        assert margin is not None
        m = int(re.search(r"margin ([+-]\d+) min", margin).group(1))  # type: ignore[union-attr]
        what = "inbound cutoff" if world_["asked"] == "inbound" else "sort cutoff"
        phrase = (
            f"exactly at the {what}"
            if m == 0
            else f"{abs(m)} minutes {'after' if m > 0 else 'before'} the {what}"
        )
        assert phrase in _text(fair.request["state"]), fair.id
        assert not MARGIN_PHRASE.search(_text(stress.request["state"])), stress.id
        for case in cases:
            controls[case.regime] += case.meta.control
            assert case.meta.control == (not case.meta.traps)
            assert 1 <= case.meta.difficulty <= 5
        n += 1
    assert controls["fair"] / n >= 0.25 and controls["stress"] / n >= 0.25


def test_gold_not_always_first():
    from s1bench.schema import clef_option_order

    ranks = set()
    for index in range(60):
        case = GEN.cases_for_world(seed=4, index=index)[0]
        if "outcome" in case.questions:
            ranks.add(clef_option_order(case.questions["outcome"]).index(str(case.gold["outcome"].answer)))
    assert ranks == {0, 1, 2}
