"""G43 `cron_match`: hand-worked gold fixtures and rendering checks (spec: specs/families/cron_match.md)."""

from __future__ import annotations

import copy
from datetime import datetime
from typing import Any

import pytest

from s1bench.gens import get_generator
from s1bench.gens.g43_cron_match import expand, fired_traps
from tests.gens._fresh_checks import generated_pairs_are_consistent, render_both

GEN = get_generator("cron_match")


def world(
    expr: str,
    ask: list[str],
    *,
    probe: str | None = None,
    after: str | None = None,
    options: dict[str, str] | None = None,
) -> dict[str, Any]:
    minute, hour, dom, month, dow = expr.split()
    return {
        "job": "report-digest",
        "expr": {"minute": minute, "hour": hour, "dom": dom, "month": month, "dow": dow},
        "year": 2027,
        "ask": ask,
        "probe": probe,
        "after": after,
        "next_options": options,
    }


# 2027 calendar: 1 January is a Friday, so 1 March is a Monday; 12 March a Friday, 14 March a Sunday,
# 15 March a Monday.
FIXTURES: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    ("weekday_job_runs_on_monday", world("0 9 * * 1-5", ["runs"], probe="2027-03-15 09:00"), {"runs": True}),
    ("weekday_job_skips_sunday", world("0 9 * * 1-5", ["runs"], probe="2027-03-14 09:00"), {"runs": False}),
    (
        # Strictly after Friday 09:00: Saturday and Sunday are skipped -> Monday 15 March 09:00.
        "next_run_skips_the_weekend",
        world(
            "0 9 * * 1-5",
            ["next"],
            after="2027-03-12 09:00",
            options={
                "A": "2027-03-13 09:00",
                "B": "2027-03-15 09:00",
                "C": "2027-03-12 09:00",
                "D": "2027-03-16 09:00",
            },
        ),
        {"next": "B"},
    ),
    # Both day fields restricted ("1" and "0"): the 1st of the month OR a Sunday.
    (
        "either_day_field_is_enough_sunday",
        world("30 6 1 * 0", ["runs"], probe="2027-03-14 06:30"),
        {"runs": True},
    ),
    (
        "either_day_field_is_enough_first",
        world("30 6 1 * 0", ["runs"], probe="2027-03-01 06:30"),
        {"runs": True},
    ),
    ("neither_day_field_matches", world("30 6 1 * 0", ["runs"], probe="2027-03-02 06:30"), {"runs": False}),
    # */20 is minutes 0, 20, 40; */6 is hours 0, 6, 12, 18.
    ("step_values", world("*/20 */6 * * *", ["runs"], probe="2027-05-05 12:40"), {"runs": True}),
    ("step_hour_not_matched", world("*/20 */6 * * *", ["runs"], probe="2027-05-05 13:40"), {"runs": False}),
    # 5-35/10 is 5, 15, 25, 35; days 10-12 of June to August.
    (
        "range_with_step_includes_the_end",
        world("5-35/10 0 10-12 6-8 *", ["runs"], probe="2027-08-12 00:35"),
        {"runs": True},
    ),
    (
        "month_outside_the_range",
        world("5-35/10 0 10-12 6-8 *", ["runs"], probe="2027-09-11 00:25"),
        {"runs": False},
    ),
]


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_gold(name, w, expected):
    assert GEN.solve(copy.deepcopy(w)) == expected
    render_both(GEN, w, expected)


def test_calendar_anchor_and_expansion():
    assert datetime(2027, 1, 1).strftime("%A") == "Friday"  # the anchor the stress rendering states
    assert datetime(2027, 3, 15).strftime("%A") == "Monday"
    assert expand("minute", "5-35/10") == [5, 15, 25, 35]
    assert expand("dom", "*/10") == [1, 11, 21, 31]
    assert expand("month", "*/3") == [1, 4, 7, 10]
    assert expand("dow", "6,0") == [0, 6]


def test_fixture_traps():
    by_name = {name: w for name, w, _ in FIXTURES}
    assert fired_traps(by_name["either_day_field_is_enough_sunday"], "fair") == ["day_fields_both_required"]
    # with 0 read as Monday, "1-5" is Tuesday to Saturday: Monday would not run
    assert "weekday_starts_monday" in fired_traps(by_name["weekday_job_runs_on_monday"], "stress")
    assert "step_read_as_value" in fired_traps(by_name["step_values"], "stress")
    assert "range_end_excluded" in fired_traps(by_name["range_with_step_includes_the_end"], "stress")


def test_generated_next_run_is_listed_once():
    for index in range(80):
        w = GEN.sample_world(GEN.world_rng(23, index), index)
        if w["next_options"]:
            values = list(w["next_options"].values())
            assert len(set(values)) == len(values)
            assert all(v > w["after"] for v in values)


def test_generated_pairs():
    generated_pairs_are_consistent(GEN)
