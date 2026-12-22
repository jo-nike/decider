"""G06 `hos_compliance`: hand-worked gold fixtures and rendering checks.

Spec: specs/families/hos_compliance.md.
"""

from __future__ import annotations

import copy
import random
from typing import Any

import pytest

from s1bench.canon import dumps_compact
from s1bench.gens import get_generator
from s1bench.gens.g06_hos_compliance import _flips, _left, _simulate
from s1bench.schema import clef_option_order

GEN = get_generator("hos_compliance")
IDS = {"none": "clean", "drive": "drive", "window": "window", "break": "break", "cycle": "cycle"}
# 11 h driving, 14 h window, break of 30 min after 8 h driving, 10 h reset, 70 h cycle
RULES = {
    "max_drive_min": 660,
    "window_min": 840,
    "break_after_min": 480,
    "break_min": 30,
    "reset_min": 600,
    "cycle_cap_min": 4200,
    "cycle_days": 8,
}


def world(
    log: list[tuple[str, str]], now: str, prior: tuple[int, ...] = (1000,), **rules: int
) -> dict[str, Any]:
    """A world from (start, status) pairs; times are 'MM-DD HH:MM' in 2026."""
    return {
        "carrier": "Transports Boréal",
        "driver": "Émile Gagnon",
        "unit": "T-4471",
        "rule_set": "Fleet duty rules, schedule 3 (fictional)",
        "design": "mixed",
        "rules": {**RULES, **rules},
        "prior_days": [{"date": f"2026-04-{20 + i:02d}", "on_duty_min": m} for i, m in enumerate(prior)],
        "entries": [
            {"start": f"2026-{t[:5]}T{t[6:]}", "status": s, "place": "Lévis", "note": "x"} for t, s in log
        ],
        "now": f"2026-{now[:5]}T{now[6:]}",
        "leg_min": 120,
        "ask": {"audit": True, "rule": True, "leg": True},
        "option_ids": dict(IDS),
        "q_style": 0,
    }


FIXTURES: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    (
        # Margin exactly 0 on the driving limit: driving 240 + 240 + 180 = 660 = limit, with 30-min
        # breaks (qualifying) between runs, so nothing is broken. At now (17:30) driving left = 0
        # < 120 -> leg false (window left 840 - 750 = 90 would also block it).
        "drive_exactly_at_limit",
        world(
            [
                ("05-04 05:00", "on_duty"),
                ("05-04 05:15", "driving"),
                ("05-04 09:15", "off"),
                ("05-04 09:45", "driving"),
                ("05-04 13:45", "off"),
                ("05-04 14:15", "driving"),
                ("05-04 17:15", "on_duty"),
            ],
            "05-04 17:30",
            prior=(1500, 1500),
        ),
        {"audit": True, "rule": "clean", "leg": False},
    ),
    (
        # One minute over: the last run is 14:15-17:16 (181 min), total 661. Before minute 17:15
        # the shift has 660 driving minutes, so minute 17:15 breaks the driving limit.
        "drive_one_minute_over",
        world(
            [
                ("05-04 05:00", "on_duty"),
                ("05-04 05:15", "driving"),
                ("05-04 09:15", "off"),
                ("05-04 09:45", "driving"),
                ("05-04 13:45", "off"),
                ("05-04 14:15", "driving"),
                ("05-04 17:16", "on_duty"),
            ],
            "05-04 17:30",
            prior=(1500, 1500),
        ),
        {"audit": False, "rule": "drive", "leg": False},
    ),
    (
        # Leg boundary, exactly 120 left: last run 14:15-15:15, total 540 -> driving left 120.
        # Window left 840 - (15:30 - 05:00 = 630) = 210; break left 480 - 60 = 420; cycle left
        # 4200 - 3000 - 570 = 630. All >= 120 -> leg true.
        "leg_exactly_120_left",
        world(
            [
                ("05-04 05:00", "on_duty"),
                ("05-04 05:15", "driving"),
                ("05-04 09:15", "off"),
                ("05-04 09:45", "driving"),
                ("05-04 13:45", "off"),
                ("05-04 14:15", "driving"),
                ("05-04 15:15", "on_duty"),
            ],
            "05-04 15:30",
            prior=(1500, 1500),
        ),
        {"audit": True, "rule": "clean", "leg": True},
    ),
    (
        # The window counts on-duty time: shift starts 05:00, closes 19:00. Driving 480 in total
        # (under 660), at most 240 between breaks; but the last run 18:30-19:30 is driving past
        # 19:00 -> window broken at 19:00. Window left at now = 840 - 870 = -30 -> leg false.
        "window_counts_on_duty",
        world(
            [
                ("05-04 05:00", "on_duty"),
                ("05-04 05:15", "driving"),
                ("05-04 09:15", "on_duty"),
                ("05-04 12:15", "off"),
                ("05-04 13:00", "driving"),
                ("05-04 16:00", "on_duty"),
                ("05-04 18:30", "driving"),
            ],
            "05-04 19:30",
        ),
        {"audit": False, "rule": "window", "leg": False},
    ),
    (
        # A 20-min stop is not a 30-min break: 240 + 250 = 490 driving with no qualifying break,
        # so minute 09:35 + 240 = 13:35 breaks the break rule. The 30-min rest ending now clears
        # the break clock: driving left 660 - 490 = 170, window left 840 - 555 = 285 -> leg true.
        "short_break_does_not_count",
        world(
            [
                ("05-04 05:00", "on_duty"),
                ("05-04 05:15", "driving"),
                ("05-04 09:15", "off"),
                ("05-04 09:35", "driving"),
                ("05-04 13:45", "off"),
            ],
            "05-04 14:15",
        ),
        {"audit": False, "rule": "break", "leg": True},
    ),
    (
        # Tie: window and cycle both first broken at 19:00. Window: 05:00 + 14 h = 19:00. Cycle:
        # work before 19:00 = 30 + 240 + 180 + 60 = 510, prior 3690, so 4200 is reached at 19:00.
        # The 330-min off is a qualifying break (not a reset). Window is earlier in the order.
        "tie_window_and_cycle",
        world(
            [
                ("05-04 05:00", "on_duty"),
                ("05-04 05:30", "driving"),
                ("05-04 09:30", "off"),
                ("05-04 15:00", "on_duty"),
                ("05-04 18:00", "driving"),
            ],
            "05-04 19:30",
            prior=(1200, 1290, 1200),
        ),
        {"audit": False, "rule": "window", "leg": False},
    ),
    (
        # Smallest feasible log: one 30-min driving entry. Nothing broken; left: driving 630,
        # window 810, break 450, cycle 4200 - 1000 - 30 = 3170 -> leg true.
        "single_entry",
        world([("05-04 05:00", "driving")], "05-04 05:30"),
        {"audit": True, "rule": "clean", "leg": True},
    ),
    (
        # Two shifts of 540 driving each, separated by off 420 + sleeper 180 = exactly 600 (a
        # reset; off and sleeper join into one rest). Shift 2 starts 02:00 May 5, window to 16:00,
        # last driving 11:45. The trailing 600-min rest is a reset completed by now -> clocks
        # clear; cycle 2000 + 1140 = 3140, left 1060 -> leg true. Without the reset, shift 2's
        # driving would break the 660 limit.
        "reset_clears_clock",
        world(
            [
                ("05-04 06:00", "on_duty"),
                ("05-04 06:15", "driving"),
                ("05-04 10:15", "off"),
                ("05-04 10:45", "driving"),
                ("05-04 15:45", "on_duty"),
                ("05-04 16:00", "off"),
                ("05-04 23:00", "sleeper"),
                ("05-05 02:00", "on_duty"),
                ("05-05 02:15", "driving"),
                ("05-05 07:15", "off"),
                ("05-05 07:45", "driving"),
                ("05-05 11:45", "on_duty"),
                ("05-05 12:00", "off"),
            ],
            "05-05 22:00",
            prior=(1000, 1000),
        ),
        {"audit": True, "rule": "clean", "leg": True},
    ),
    (
        # Midnight crossing: shift from 15:00; driving 300 + 361 = 661 (break of 30 min between).
        # Before minute 02:45 May 5 the shift has 300 + 360 = 660 -> driving limit broken at 02:45.
        # At now a 14-min rest (no break): driving left -1 -> leg false. Split by calendar day the
        # driving looks like 525 + 166.
        "midnight_crossing",
        world(
            [
                ("05-04 15:00", "on_duty"),
                ("05-04 15:15", "driving"),
                ("05-04 20:15", "off"),
                ("05-04 20:45", "driving"),
                ("05-05 02:46", "off"),
            ],
            "05-05 03:00",
            prior=(2000,),
        ),
        {"audit": False, "rule": "drive", "leg": False},
    ),
    (
        # Cycle cap: prior 4070, then 30 on duty and driving from 05:30; cycle reaches 4200 after
        # 100 driving minutes, at 07:10. Nothing else is close -> rule cycle; leg false.
        "cycle_cap",
        world(
            [("05-04 05:00", "on_duty"), ("05-04 05:30", "driving")],
            "05-04 08:30",
            prior=(1000, 1000, 1000, 1070),
        ),
        {"audit": False, "rule": "cycle", "leg": False},
    ),
]


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_gold(name, w, expected):
    assert GEN.solve(copy.deepcopy(w)) == expected


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_renders_both_regimes(name, w, expected):
    fair = GEN.render(w, "fair", random.Random(0))
    stress = GEN.render(w, "stress", random.Random(0))
    assert set(fair.request["questions"]) == set(expected) == set(stress.request["questions"])
    assert fair.request["questions"] == stress.request["questions"]


def test_fixture_first_break_times():
    by_name = {name: w for name, w, _ in FIXTURES}
    first = _simulate(by_name["drive_one_minute_over"])["first"]
    assert first["drive"] is not None and first["window"] is None
    tie = _simulate(by_name["tie_window_and_cycle"])["first"]
    assert tie["window"] == tie["cycle"]
    assert _simulate(by_name["short_break_does_not_count"])["rems"]["break"] == 480
    assert _simulate(by_name["reset_clears_clock"])["reset_at_now"]


def test_fixture_traps():
    by_name = {name: w for name, w, _ in FIXTURES}
    assert _flips(by_name["window_counts_on_duty"])["window_counts_on_duty"]
    assert _flips(by_name["short_break_does_not_count"])["short_break_does_not_count"]
    assert _flips(by_name["reset_clears_clock"])["reset_clears_clock"]
    assert _flips(by_name["midnight_crossing"])["midnight_crossing"]
    assert _flips(by_name["tie_window_and_cycle"])["window_counts_on_duty"]  # the rule answer moves to cycle
    assert not any(_flips(by_name["single_entry"]).values())
    assert not any(_flips(by_name["drive_exactly_at_limit"]).values())


def _text(state: Any) -> str:
    return state if isinstance(state, str) else dumps_compact(state)


PRECOMPUTED = (
    "to spare",
    "driving left",
    "As of now",
    "as_of_now",
    "first broken at",
    "exactly at the limit",
)


def test_renderings_match_spec():
    controls = {"fair": 0, "stress": 0}
    n = 0
    for index in range(120):
        cases = GEN.cases_for_world(seed=21, index=index)
        w = cases[0].provenance.world
        assert w is not None
        fair, stress = cases
        assert fair.regime == "fair" and stress.regime == "stress"
        asked = {qid for qid in ("audit", "rule", "leg") if w["ask"][qid]}
        assert set(fair.questions) == asked
        assert fair.questions == stress.questions  # same ids, wording, options
        if "rule" in asked:
            assert set(fair.questions["rule"]["criteria"]) == set(w["option_ids"].values())
            assert len(fair.questions["rule"]["criteria"]) == 5
        # fair carries the precomputed "left" values; stress carries nothing precomputed
        rems = _simulate(w)["rems"]
        fair_text, stress_text = _text(fair.request["state"]), _text(stress.request["state"])
        assert f"driving left this shift {_left(rems['drive'])}" in fair_text, fair.id
        assert f"cycle time left {_left(rems['cycle'])}" in fair_text, fair.id
        assert "to spare" in fair_text or " over" in fair_text or "exactly at the limit" in fair_text
        for phrase in PRECOMPUTED:
            assert phrase not in stress_text, (stress.id, phrase)
        # every rendering states the tie-break and the boundary conventions
        for text in (fair_text, stress_text):
            assert "driving limit, duty window, break, cycle" in text
            assert "until now" in text
        for case in cases:
            controls[case.regime] += case.meta.control
            assert case.meta.control == (not case.meta.traps)
            assert 1 <= case.meta.difficulty <= 5
        assert set(fair.meta.traps) <= {"reset_clears_clock", "midnight_crossing"}
        n += 1
    assert controls["fair"] / n >= 0.25 and controls["stress"] / n >= 0.25


def test_gold_not_always_first():
    ranks = set()
    for index in range(60):
        case = GEN.cases_for_world(seed=4, index=index)[0]
        if "rule" in case.questions:
            ranks.add(clef_option_order(case.questions["rule"]).index(str(case.gold["rule"].answer)))
    assert ranks == {0, 1, 2, 3, 4}
