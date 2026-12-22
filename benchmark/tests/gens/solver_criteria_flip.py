"""Independent solver for the `criteria_flip` family, written from specs/families/criteria_flip.md only."""

from __future__ import annotations

from datetime import datetime

_IDS = {
    "deadline": ("urgent", "queue"),
    "tier": ("vip", "desk"),
    "legal": ("escalate", "route"),
}


def _minutes(t: str) -> int:
    dt = datetime.strptime(t, "%Y-%m-%dT%H:%M")
    return dt.toordinal() * 1440 + dt.hour * 60 + dt.minute


def _outcome(world: dict) -> str:
    kind = world["kind"]
    if kind == "deadline":
        if world["deadline"] is None:
            return "low"
        d = _minutes(world["deadline"]) - _minutes(world["received"])
        if d <= world["window_h"] * 60:
            return "top"
        if d <= 168 * 60:
            return "mid"
        return "low"
    if kind == "tier":
        total = sum(world["spend"])
        if total >= world["gold_min"]:
            return "top"
        if total >= world["silver_min"]:
            return "mid"
        return "low"
    if kind == "legal":
        if world["legal_threat"]:
            return "top"
        if world["manager_request"]:
            return "mid"
        return "low"
    raise ValueError(f"unknown kind {kind!r}")


def solve(world: dict) -> dict:
    noul_id, choice_id = _IDS[world["kind"]]
    outcome = _outcome(world)
    out: dict = {noul_id: outcome == "top"}
    if world.get("option_ids") is not None:
        out[choice_id] = world["option_ids"][outcome]
    return out
