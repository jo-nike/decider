"""Independent solver for the `label_anchor` family, written from specs/families/label_anchor.md only."""

from __future__ import annotations

from datetime import datetime


def _value(metric: dict) -> int:
    kind = metric["kind"]
    if kind == "sum":
        return sum(metric["parts"])
    if kind == "max":
        return max(metric["readings"])
    start = datetime.strptime(metric["start"], "%Y-%m-%dT%H:%M")
    end = datetime.strptime(metric["end"], "%Y-%m-%dT%H:%M")
    return int((end - start).total_seconds()) // 60


def _tier(metric: dict) -> int:
    v = _value(metric)
    return sum(1 for t in metric["thresholds"] if v >= t)


def solve(world: dict) -> dict:
    record_tier = max(_tier(m) for m in world["metrics"])
    out: dict = {}
    if world["choice_id"] is not None:
        out[world["choice_id"]] = world["tier_ids"][record_tier]
    if world["noul_id"] is not None:
        out[world["noul_id"]] = record_tier >= world["action_tier"]
    return out
