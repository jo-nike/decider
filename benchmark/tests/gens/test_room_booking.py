"""G29 `room_booking`: hand-worked gold fixtures and rendering checks (spec: specs/families/room_booking.md)."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from s1bench.gens import get_generator
from s1bench.gens.g29_room_booking import fired_traps
from tests.gens._fresh_checks import generated_pairs_are_consistent, render_both

GEN = get_generator("room_booking")


def room(rid: str, capacity: int, *bookings: tuple[int, int]) -> dict[str, Any]:
    return {
        "id": rid,
        "capacity": capacity,
        "bookings": [{"start": s, "end": e, "by": "Maude"} for s, e in bookings],
    }


def world(
    buffer: int,
    rooms: list[dict[str, Any]],
    start: int,
    end: int,
    people: int,
    ask: list[str],
    probe: str | None,
) -> dict[str, Any]:
    return {
        "site": "Bureau Limoilou",
        "day": "Tuesday",
        "buffer": buffer,
        "rooms": rooms,
        "request": {"start": start, "end": end, "people": people, "by": "Hugo"},
        "ask": ask,
        "probe": probe,
        "style": 0,
    }


ROOMS = [room("atrium", 6, (540, 600)), room("bouleau", 10, (600, 660)), room("cedre", 4)]

FIXTURES: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    (
        # Request 10:00-11:00 for 5, no buffer. Atrium (6 seats): its booking ends at 10:00, exactly when
        # the request starts -> no overlap -> free. Bouleau: booked 10:00-11:00 -> overlap. Cèdre: 4 seats
        # < 5. Only Atrium can host.
        "touching_booking_is_free_without_buffer",
        world(0, copy.deepcopy(ROOMS), 600, 660, 5, ["free", "room"], "atrium"),
        {"free": True, "room": "atrium"},
    ),
    (
        # Same day with a 10-minute turnover: Atrium's booking ends 0 min before the request -> not
        # enough. No room can host.
        "buffer_blocks_touching_booking",
        world(10, copy.deepcopy(ROOMS), 600, 660, 5, ["free", "room"], "atrium"),
        {"free": False, "room": "no_room"},
    ),
    (
        # 15-minute turnover; Atrium is booked 09:00-09:45, exactly 15 min before the 10:00 request ->
        # enough. Fjord (8 seats, empty) is free too. Smallest capacity that can host: Atrium (6).
        "exact_buffer_is_enough_and_smallest_room_wins",
        world(
            15,
            [room("atrium", 6, (540, 585)), room("fjord", 8), room("cedre", 4)],
            600,
            660,
            5,
            ["room"],
            None,
        ),
        {"room": "atrium"},
    ),
    (
        # A booking that starts exactly when the request ends (11:00) does not overlap either.
        "booking_starting_at_request_end",
        world(
            0,
            [room("atrium", 6, (660, 720)), room("cedre", 4), room("fjord", 3)],
            600,
            660,
            6,
            ["free"],
            "atrium",
        ),
        {"free": True},
    ),
]


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_gold(name, w, expected):
    assert GEN.solve(copy.deepcopy(w)) == expected
    render_both(GEN, w, expected)


def test_fixture_traps():
    by_name = {name: w for name, w, _ in FIXTURES}
    assert "touching_is_conflict" in fired_traps(by_name["touching_booking_is_free_without_buffer"], "stress")
    # ignoring the buffer makes Atrium free again
    assert "buffer_ignored" in fired_traps(by_name["buffer_blocks_touching_booking"], "stress")
    # the largest free room would be Fjord
    assert "largest_room" in fired_traps(by_name["exact_buffer_is_enough_and_smallest_room_wins"], "fair")


def test_generated_pairs():
    generated_pairs_are_consistent(GEN)
