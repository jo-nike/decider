"""Independent solver for the `room_booking` family, written from specs/families/room_booking.md only."""

from __future__ import annotations


def _can_host(room: dict, request: dict, buffer: int) -> bool:
    if room["capacity"] < request["people"]:
        return False
    return all(
        b["end"] + buffer <= request["start"] or request["end"] + buffer <= b["start"]
        for b in room["bookings"]
    )


def solve(world: dict) -> dict:
    request = world["request"]
    buffer = world["buffer"]
    hosts = [room for room in world["rooms"] if _can_host(room, request, buffer)]
    out: dict = {}
    if "free" in world["ask"]:
        matches = [room for room in world["rooms"] if room["id"] == world["probe"]]
        assert len(matches) == 1, f"probe {world['probe']!r} matches {len(matches)} rooms"
        out["free"] = _can_host(matches[0], request, buffer)
    if "room" in world["ask"]:
        out["room"] = min(hosts, key=lambda room: room["capacity"])["id"] if hosts else "no_room"
    return out
