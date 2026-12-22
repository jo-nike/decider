"""Independent solver for the `entity_grid` family, written from specs/families/entity_grid.md only."""

from __future__ import annotations

import operator
from datetime import date

_OPS = {">=": operator.ge, ">": operator.gt, "<=": operator.le, "<": operator.lt}


def _holds(cond: dict, row: dict, as_of: date) -> bool:
    kind = cond["kind"]
    if kind == "number":
        return _OPS[cond["op"]](row["numbers"][cond["field"]]["total"], cond["value"])
    if kind == "days":
        days = (as_of - date.fromisoformat(row["dates"][cond["field"]])).days
        return _OPS[cond["op"]](days, cond["value"])
    if kind == "category":
        inside = row["categories"][cond["field"]] in cond["values"]
        if cond["op"] == "in":
            return inside
        if cond["op"] == "not_in":
            return not inside
        raise ValueError(f"unknown category op {cond['op']!r}")
    raise ValueError(f"unknown condition kind {kind!r}")


def solve(world: dict) -> dict:
    as_of = date.fromisoformat(world["as_of"])
    effective = {}
    for row in world["rows"]:
        effective[row["id"]] = row  # last listed row wins
    rule = world["rule"]
    combine = all if rule["combine"] == "all" else any
    if rule["combine"] not in ("all", "any"):
        raise ValueError(f"unknown combine {rule['combine']!r}")
    return {
        ask["qid"]: combine(_holds(c, effective[ask["id"]], as_of) for c in rule["conditions"])
        for ask in world["asks"]
    }
