"""Independent solver for the `oos_intents` family, written from specs/families/oos_intents.md only."""

from __future__ import annotations


def solve(world: dict) -> dict:
    target = world["message"]["intent"]
    gold = world["none_id"]
    if target is not None:
        for entry in world["intents"] + world["extra_intents"]:
            if entry["key"] == target:
                gold = entry["id"]
                break
    return {world["qid"]: gold}
