"""Independent solver for the `run_rules` family, written from specs/families/run_rules.md only."""

from __future__ import annotations

from itertools import pairwise


def _fires_at(i: int, readings: list[int], centre: int, limit: int, rule: dict) -> bool:
    """Whether the rule fires at 1-based reading number i."""
    kind = rule["kind"]
    if kind == "above_centre_run":
        k = rule["k"]
        return i >= k and all(v > centre for v in readings[i - k : i])
    if kind == "rising_run":
        k = rule["k"]
        if i < k:
            return False
        run = readings[i - k : i]
        return all(b > a for a, b in pairwise(run))
    if kind == "m_of_w":
        m, w = rule["m"], rule["w"]
        return i >= w and sum(1 for v in readings[i - w : i] if v > limit) >= m
    raise ValueError(f"unknown rule kind {kind!r}")


def _first_fire(world: dict) -> int | None:
    readings = world["readings"]
    for i in range(1, len(readings) + 1):
        if _fires_at(i, readings, world["centre"], world["limit"], world["rule"]):
            return i
    return None


def _streak_level(readings: list[int], centre: int) -> int:
    longest = current = 0
    for v in readings:
        current = current + 1 if v > centre else 0
        longest = max(longest, current)
    if longest <= 1:
        return 0
    if longest <= 3:
        return 1
    if longest <= 5:
        return 2
    return 3


def solve(world: dict) -> dict:
    first = _first_fire(world)
    out: dict = {}
    for qid in world["ask"]:
        if qid == "alarm":
            out["alarm"] = first is not None
        elif qid == "first":
            matches = [oid for oid, value in world["first_options"].items() if value == first]
            assert len(matches) == 1, f"expected exactly one option for first fire {first}, got {matches}"
            out["first"] = matches[0]
        elif qid == "streak":
            out["streak"] = _streak_level(world["readings"], world["centre"])
        else:
            raise ValueError(f"unknown question {qid!r}")
    return out
