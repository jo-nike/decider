"""Independent solver for the `workflow_fsm` family, written from specs/families/workflow_fsm.md only."""

from __future__ import annotations


def solve(world: dict) -> dict:
    table = {(t["from"], t["event"]): t["to"] for t in world["transitions"]}
    assert len(table) == len(world["transitions"]), "duplicate (from, event) pair"
    policy = world["undefined"]
    if policy not in ("ignore", "halt"):
        raise ValueError(f"unknown undefined policy {policy!r}")

    state = world["start"]
    visited = [state]
    for event in sorted(world["events"], key=lambda e: e["seq"]):
        key = (state, event["event"])
        if key in table:
            state = table[key]
        elif policy == "halt":
            state = "suspended"
        visited.append(state)

    out: dict = {}
    if "final" in world["ask"]:
        out["final"] = state
    if "reached" in world["ask"]:
        out["reached"] = world["probe"] in visited
    return out
