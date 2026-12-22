"""Independent solver for the `needle` family, written from specs/families/needle.md only."""

from __future__ import annotations


def solve(world: dict) -> dict:
    events = world["events"]
    by_msg = {e["msg"]: e for e in events}

    def binding(event: dict) -> tuple:
        while event["kind"] != "set":
            event = by_msg[event["refers_to"]]
        return (event["entity"], event["ctx"])

    withdrawn: set[str] = set()
    for event in sorted(events, key=lambda e: e["pos"], reverse=True):
        if event["kind"] == "retract" and event["msg"] not in withdrawn:
            withdrawn.add(event["refers_to"])

    in_force = [
        e
        for e in events
        if e["kind"] in ("set", "amend")
        and e["msg"] not in withdrawn
        and binding(e) == (world["target"], "here")
    ]
    gold = max(in_force, key=lambda e: e["pos"])["value"]
    return {world["qid"]: gold}
