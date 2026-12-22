"""Independent solver for ``linehaul_plan``, written only from specs/families/linehaul_plan.md."""

from __future__ import annotations


def _transit(miles: int, speed: int) -> int:
    return miles * 60 // speed


def _mode(world: dict) -> tuple[str, dict]:
    deadline = world["deadline"]
    weight = world["weight_lb"]
    on_time: dict[str, bool] = {}
    best = None
    for o in world["options"]:
        per_mile = o["rate_unit"] == "mile"
        base = o["rate_cents"] * (o["miles"] if per_mile else weight // 100)
        cost = max(base, o["min_cents"]) + o["fixed_cents"]
        arrival = o["depart"] + _transit(o["miles"], o["speed_mph"]) + o["handling_min"]
        ok = arrival <= deadline
        on_time[o["id"]] = ok
        if ok:
            key = (cost, arrival, o["id"])
            if best is None or key < best:
                best = key
    choice = best[2] if best else "none"
    return choice, {"time": on_time}


def _consolidate(world: dict) -> tuple[str, dict]:
    a, b = world["loads"]
    fit = (
        a["weight_lb"] + b["weight_lb"] <= world["cap_lb"]
        and a["pallets"] + b["pallets"] <= world["positions"]
    )
    speed = world["speed_mph"]
    a1 = world["depart"] + _transit(world["leg_miles"][0], speed)
    a2 = a1 + world["unload_min"] + _transit(world["leg_miles"][1], speed)
    t1 = a1 <= a["deadline"]
    t2 = a2 <= b["deadline"]
    ids = world["option_ids"]
    choice = ids["consolidate"] if fit and t1 and t2 else ids["split"]
    return choice, {"fit": fit, "first": t1, "second": t2}


def _dispatch(world: dict) -> tuple[str, dict]:
    inbound = world["inbound"]
    space = world["positions"] - world["loaded"]
    room = inbound["pallets"] <= space
    added = min(inbound["pallets"], space)
    ready = inbound["depart"] + _transit(inbound["miles"], inbound["speed_mph"]) + world["transfer_min"]
    arrival_ok = ready <= world["deadline"]
    volume_ok = added >= world["threshold"]
    ids = world["option_ids"]
    choice = ids["wait"] if arrival_ok and volume_ok else ids["now"]
    return choice, {"arrival": arrival_ok, "volume": volume_ok, "room": room}


def _crossdock(world: dict) -> tuple[str, dict]:
    door: dict[str, bool] = {}
    time: dict[str, bool] = {}
    best = None
    for h in world["hubs"]:
        arrive = world["depart"] + _transit(h["in_miles"], h["speed_mph"])
        start = max(arrive, h["door_open"])
        final = start + h["handling_min"] + _transit(h["out_miles"], h["speed_mph"])
        qualifies = h["doors_free"] >= world["doors_needed"]
        door[h["id"]] = qualifies
        time[h["id"]] = final <= world["deadline"]
        if qualifies:
            key = (final, h["id"])
            if best is None or key < best:
                best = key
    choice = best[1] if best else "none"
    return choice, {"door": door, "time": time}


def _loading(world: dict) -> tuple[str, dict]:
    ships = {s["ref"]: s for s in world["shipments"]}
    fits: dict[str, bool] = {}
    best = None
    for c in world["candidates"]:
        items = [ships[r] for r in c["items"]]
        w = sum(s["weight_lb"] for s in items)
        v = sum(s["cuft"] for s in items)
        r = sum(s["rate_cents"] * s["weight_lb"] // 100 for s in items)
        ok = w <= world["cap_lb"] and v <= world["cap_cuft"]
        fits[c["id"]] = ok
        if ok:
            key = (-r, w, c["id"])
            if best is None or key < best:
                best = key
    choice = best[2] if best else "none"
    return choice, {"fit": fits}


_SUBTYPES = {
    "mode": _mode,
    "consolidate": _consolidate,
    "dispatch": _dispatch,
    "crossdock": _crossdock,
    "loading": _loading,
}


def solve(world: dict) -> dict:
    choice, nouls = _SUBTYPES[world["subtype"]](world)
    questions = world["questions"]
    answers: dict = {questions[0]["qid"]: choice}
    for q in questions[1:]:
        value = nouls[q["kind"]]
        if "target" in q and q["target"] is not None:
            value = value[q["target"]]
        answers[q["qid"]] = value
    return answers
