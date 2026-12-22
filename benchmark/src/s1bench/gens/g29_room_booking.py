"""G29 `room_booking`: can a meeting room host a requested slot, and which room should be booked?

A world is one office floor with 3-4 rooms (distinct capacities), each with a day's bookings, a
turnover buffer (0, 10 or 15 minutes) and one meeting request (start, end, group size). The gold
is whether a named room can host the request (noul ``free``) and which room the booking rule
selects (choice ``room``: the smallest free room that fits, or none). The full specification is
``specs/families/room_booking.md``.

Fair renderings precompute the gap between each booking and the request; stress renderings give
raw clock times in unsorted order.
"""

from __future__ import annotations

import random
from typing import Any

from s1bench.gens._common import PEOPLE, clock, control_fields, md_table, target_rank
from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = ("touching_is_conflict", "buffer_ignored", "capacity_ignored", "largest_room")
NONE_ID = "no_room"
ROOMS = {
    "atrium": "Atrium", "bouleau": "Bouleau", "cedre": "Cèdre", "erable": "Érable", "fjord": "Fjord",
    "glacier": "Glacier", "harfang": "Harfang", "lupin": "Lupin", "meleze": "Mélèze", "pin_blanc": "Pin blanc",
    "quartz": "Quartz", "riviere": "Rivière", "sapin": "Sapin", "toundra": "Toundra", "verger": "Verger",
}  # fmt: skip
SITES = ["Bureau Limoilou", "Campus Saint-Roch", "Édifice du Canal", "Pavillon Outremont", "Tour Belvédère"]
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
CAPACITIES = [4, 6, 8, 10, 12, 16, 20]


def room_free(room: dict[str, Any], request: dict[str, Any], buffer: int, mode: str = "") -> bool:
    """True when ``room`` can host ``request``. ``mode`` selects a naive reading (traps only)."""
    if mode != "capacity_ignored" and room["capacity"] < request["people"]:
        return False
    gap = 0 if mode == "buffer_ignored" else buffer
    for booking in room["bookings"]:
        before = booking["end"] + gap <= request["start"]
        after = request["end"] + gap <= booking["start"]
        if mode == "touching_is_conflict":  # reads "exactly enough" as not enough
            before = booking["end"] + gap < request["start"]
            after = request["end"] + gap < booking["start"]
        if not (before or after):
            return False
    return True


def pick_room(world: dict[str, Any], mode: str = "") -> str | None:
    free = [r for r in world["rooms"] if room_free(r, world["request"], world["buffer"], mode)]
    if not free:
        return None
    best = max if mode == "largest_room" else min
    return best(free, key=lambda r: r["capacity"])["id"]


def _answers(world: dict[str, Any], mode: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    if "free" in world["ask"]:
        probe = next(r for r in world["rooms"] if r["id"] == world["probe"])
        out["free"] = room_free(probe, world["request"], world["buffer"], mode)
    if "room" in world["ask"]:
        out["room"] = pick_room(world, mode) or NONE_ID
    return out


def fired_traps(world: dict[str, Any], regime: str) -> list[str]:
    truth = _answers(world)
    return [t for t in TRAPS if _answers(world, t) != truth]


def _shapes(world: dict[str, Any]) -> list[str]:
    request = world["request"]
    out = []
    bookings = [b for r in world["rooms"] for b in r["bookings"]]
    if any(b["end"] == request["start"] or b["start"] == request["end"] for b in bookings):
        out.append("touching_is_conflict")
    if world["buffer"]:
        out.append("buffer_ignored")
    if any(r["capacity"] < request["people"] for r in world["rooms"]):
        out.append("capacity_ignored")
    return out


def _rules(world: dict[str, Any]) -> str:
    buffer = world["buffer"]
    base = "A booking holds its room from its start time up to, but not including, its end time. "
    if buffer:
        base += (
            "A room can host a request only if it seats the whole group, the request does not overlap any "
            f"booking in that room, and the turnover rule holds: at least {buffer} minutes must separate the "
            f"request from every booking before or after it in that room (exactly {buffer} minutes is enough). "
        )
    else:
        base += (
            "A room can host a request only if it seats the whole group and the request does not overlap any "
            "booking in that room. No turnover time is needed: a meeting may start at the very minute the "
            "previous one ends. "
        )
    return base + (
        "Booking rule: among the rooms that can host the request, book the one with the smallest "
        "capacity; if no room can host it, book none."
    )


def _gap_note(booking: dict[str, Any], request: dict[str, Any]) -> str:
    if booking["end"] <= request["start"]:
        gap = request["start"] - booking["end"]
        return f"ends {gap} min before the request starts" if gap else "ends exactly when the request starts"
    if request["end"] <= booking["start"]:
        gap = booking["start"] - request["end"]
        return f"starts {gap} min after the request ends" if gap else "starts exactly when the request ends"
    return "overlaps the request"


class RoomBookingGenerator(Generator):
    spec = FamilySpec(
        code="G29",
        name="room_booking",
        version=1,
        domain="everyday",
        title="Meeting-room availability with turnover buffers and capacity",
        skills=("interval_overlap", "boundary_inclusivity", "rule_selection"),
        default_count=250,
    )

    # ---------------------------------------------------------------- world

    def _draw(self, rng: random.Random) -> dict[str, Any]:
        buffer = rng.choice([0, 0, 10, 15])
        capacities = rng.sample(CAPACITIES, rng.choice([3, 3, 4]))
        organisers = rng.sample(PEOPLE, 24)
        rooms = []
        for capacity in capacities:
            bookings, t = [], 8 * 60 + rng.choice([0, 30, 60, 90])
            while t < 17 * 60 and len(bookings) < 5:
                end = t + rng.choice([30, 45, 60, 60, 90, 120])
                if end > 18 * 60:
                    break
                bookings.append({"start": t, "end": end, "by": organisers.pop()})
                t = end + rng.choice([buffer, buffer, buffer + 5, 30, 60, 90, 120])
            rng.shuffle(bookings)
            rooms.append({"capacity": capacity, "bookings": bookings})
        # the request hugs one booking of one room, so boundaries matter
        anchor = rng.choice([b for r in rooms for b in r["bookings"]])
        offset = rng.choice([0, 0, buffer, buffer, max(0, buffer - 5), 5, 20])
        duration = rng.choice([30, 45, 60, 90])
        start = anchor["end"] + offset if rng.random() < 0.5 else anchor["start"] - offset - duration
        start = min(max(start, 8 * 60), 18 * 60 - duration)
        people = rng.choice([2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 14])
        return {
            "site": rng.choice(SITES),
            "day": rng.choice(DAYS),
            "buffer": buffer,
            "rooms": rooms,
            "request": {"start": start, "end": start + duration, "people": people, "by": organisers.pop()},
        }

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        want_free = balanced_slot(name, index, 2, salt="truth") == 0
        ask = (["free"], ["room"], ["free", "room"], ["free", "room"])[
            balanced_slot(name, index, 4, salt="ask")
        ]
        want_trap = balanced_slot(name, index, 8, salt="trap") < 5
        want_none = "room" in ask and balanced_slot(name, index, 6, salt="none") == 0
        for attempt in range(6000):
            world = self._draw(rng)
            n = len(world["rooms"])
            rank = target_rank(name, index, n + 1)
            free = [room_free(r, world["request"], world["buffer"]) for r in world["rooms"]]
            if "room" in ask and (not any(free)) != want_none and attempt < 5000:
                continue
            probes = [i for i in range(n) if free[i] == want_free]
            if "free" in ask and not probes:
                continue
            ids: list[str] = []
            for _ in range(40):  # room names such that the gold option sorts at the target rank
                ids = rng.sample(sorted(ROOMS), n)
                for room, rid in zip(world["rooms"], ids, strict=True):
                    room["id"] = rid
                order = sorted([*ids, NONE_ID])
                if "room" not in ask or order.index(pick_room(world) or NONE_ID) == rank:
                    break
            else:
                continue
            world["ask"] = ask
            world["probe"] = ids[rng.choice(probes)] if "free" in ask else None
            world["style"] = rng.randrange(6)
            if attempt < 4000 and want_trap != bool(fired_traps(world, "stress")):
                continue
            return world
        raise RuntimeError(f"{name}: no world for index {index}")

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        return _answers(world)

    def explain(self, world: dict[str, Any]) -> str | None:
        free = [r["id"] for r in world["rooms"] if room_free(r, world["request"], world["buffer"])]
        request = world["request"]
        fired = fired_traps(world, "stress")
        return (
            f"request {clock(request['start'])}-{clock(request['end'])} for {request['people']}, buffer "
            f"{world['buffer']} min; rooms that can host: {', '.join(free) or 'none'}; booked: "
            f"{pick_room(world) or 'none'}" + (f"; traps: {', '.join(fired)}" if fired else "")
        )

    # ---------------------------------------------------------------- rendering

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        questions: dict[str, Any] = {}
        if "free" in world["ask"]:
            questions["free"] = {
                "type": "noul",
                "instructions": f"Under the stated rules, can room {ROOMS[world['probe']]} host the requested meeting?",
            }
        if "room" in world["ask"]:
            criteria = {r["id"]: f"Room {ROOMS[r['id']]}" for r in world["rooms"]}
            criteria[NONE_ID] = "No room can host the request"
            questions["room"] = {
                "type": "choice",
                "instructions": "Under the booking rule, which room should be booked for the request?",
                "criteria": dict(sorted(criteria.items())),
            }
        return questions

    def _constraints(self, world: dict[str, Any]) -> list[dict[str, Any]]:
        if world["ask"] != ["free", "room"]:
            return []
        return [{"kind": "implies", "a": {"q": "room", "is": world["probe"]}, "b": {"q": "free", "is": True}}]

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        request, rooms = world["request"], world["rooms"]
        ask_line = (
            f"Request from {request['by']}: {world['day']} {clock(request['start'])} to {clock(request['end'])}, "
            f"{request['people']} people."
        )
        head = f"{world['site']}, room bookings for {world['day']}."
        rules = _rules(world)
        fmt: Format
        state: Any
        if regime == "fair":
            fmt = rng.choice(["table", "json", "prose"])
            if fmt == "json":
                state = {
                    "site": world["site"],
                    "rules": rules,
                    "request": {
                        "day": world["day"],
                        "start": clock(request["start"]),
                        "end": clock(request["end"]),
                        "people": request["people"],
                    },
                    "rooms": [
                        {
                            "room": ROOMS[r["id"]],
                            "seats": r["capacity"],
                            "bookings": [
                                {
                                    "start": clock(b["start"]),
                                    "end": clock(b["end"]),
                                    "versus_request": _gap_note(b, request),
                                }
                                for b in sorted(r["bookings"], key=lambda b: b["start"])
                            ],
                        }
                        for r in rooms
                    ],
                }
            elif fmt == "table":
                rows = [
                    [
                        ROOMS[r["id"]],
                        r["capacity"],
                        f"{clock(b['start'])}-{clock(b['end'])}",
                        _gap_note(b, request),
                    ]
                    for r in rooms
                    for b in sorted(r["bookings"], key=lambda b: b["start"])
                ]
                state = "\n".join(
                    [
                        head,
                        rules,
                        ask_line,
                        "",
                        md_table(["room", "seats", "booking", "versus the request (precomputed)"], rows),
                    ]
                )
            else:
                parts = [head, rules, ask_line, "Existing bookings, with the gap to the request precomputed:"]
                for r in rooms:
                    notes = "; ".join(
                        f"{clock(b['start'])}-{clock(b['end'])} ({_gap_note(b, request)})"
                        for b in sorted(r["bookings"], key=lambda b: b["start"])
                    )
                    parts.append(f"Room {ROOMS[r['id']]} (seats {r['capacity']}): {notes}.")
                state = " ".join(parts)
        else:
            fmt = rng.choice(["json", "table", "log", "messages"])
            if fmt == "json":
                state = {
                    "site": world["site"],
                    "policy": rules,
                    "rooms": {ROOMS[r["id"]]: {"seats": r["capacity"]} for r in rooms},
                    "bookings": [
                        {
                            "room": ROOMS[r["id"]],
                            "from": clock(b["start"]),
                            "to": clock(b["end"]),
                            "organiser": b["by"],
                        }
                        for r in rooms
                        for b in r["bookings"]
                    ],
                    "request": {
                        "organiser": request["by"],
                        "day": world["day"],
                        "from": clock(request["start"]),
                        "to": clock(request["end"]),
                        "people": request["people"],
                    },
                }
            elif fmt == "table":
                rows = [
                    [ROOMS[r["id"]], b["by"], clock(b["start"]), clock(b["end"])]
                    for r in rooms
                    for b in r["bookings"]
                ]
                rng.shuffle(rows)
                state = "\n".join(
                    [
                        head,
                        rules,
                        "Rooms: " + ", ".join(f"{ROOMS[r['id']]} seats {r['capacity']}" for r in rooms) + ".",
                        "",
                        md_table(["room", "organiser", "start", "end"], rows),
                        "",
                        ask_line,
                    ]
                )
            elif fmt == "log":
                lines = [
                    f"BOOKED room={ROOMS[r['id']].replace(' ', '_')} start={clock(b['start'])} end={clock(b['end'])} by={b['by']}"
                    for r in rooms
                    for b in r["bookings"]
                ]
                rng.shuffle(lines)
                state = "\n".join(
                    [
                        f"# {head}",
                        f"# {rules}",
                        *(
                            f"ROOM name={ROOMS[r['id']].replace(' ', '_')} seats={r['capacity']}"
                            for r in rooms
                        ),
                        *lines,
                        f"REQUEST start={clock(request['start'])} end={clock(request['end'])} people={request['people']} by={request['by']}",
                    ]
                )
            else:
                state = [
                    {"role": "system", "content": f"{head} {rules}"},
                    *(
                        {
                            "role": "assistant",
                            "content": f"Room {ROOMS[r['id']]} seats {r['capacity']}. Booked: "
                            + ", ".join(
                                f"{clock(b['start'])}-{clock(b['end'])} ({b['by']})" for b in r["bookings"]
                            )
                            + ".",
                        }
                        for r in rooms
                    ),
                    {
                        "role": "user",
                        "content": f"{request['by']} here. I need a room on {world['day']} from {clock(request['start'])} "
                        f"to {clock(request['end'])} for {request['people']} people.",
                    },
                ]
        traps, control, tags = control_fields(fired_traps(world, regime), _shapes(world))
        difficulty = 1 + (regime == "stress") + (world["buffer"] > 0) + min(2, len(traps))
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt,
            difficulty=min(5, difficulty),
            traps=traps,
            control=control,
            tags=tags,
            constraints=self._constraints(world),
        )


GENERATOR = RoomBookingGenerator()
