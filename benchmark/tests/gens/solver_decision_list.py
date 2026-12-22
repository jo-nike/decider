"""Independent solver for the `decision_list` family, written from specs/families/decision_list.md only."""

from __future__ import annotations

from datetime import date

_OPS = {
    ">=": lambda a, b: a >= b,
    ">": lambda a, b: a > b,
    "<=": lambda a, b: a <= b,
    "<": lambda a, b: a < b,
}


def _holds(atom: dict, record: dict, case_date: date) -> bool:
    kind = atom["kind"]
    if kind == "category":
        inside = record["category"] in atom["values"]
        return inside if atom["op"] == "in" else not inside
    if kind == "flag":
        return record["flags"][atom["field"]] == atom["value"]
    if kind == "number":
        return _OPS[atom["op"]](record["numbers"][atom["field"]]["value"], atom["value"])
    if kind == "days":
        days = (case_date - date.fromisoformat(record["dates"][atom["field"]])).days
        return _OPS[atom["op"]](days, atom["value"])
    raise ValueError(f"unknown atom kind {kind!r}")


def _in_force(rule: dict, case_date: date) -> tuple[list, str]:
    amendment = rule.get("amendment")
    if amendment and date.fromisoformat(amendment["effective"]) <= case_date:
        return amendment["when"], amendment["then"]
    return rule["when"], rule["then"]


def solve(world: dict) -> dict:
    case_date = date.fromisoformat(world["case_date"])
    record = world["record"]
    rules = world["rules"]

    order = [r for r in rules if r.get("overrides") is None]
    for rule in rules:
        if rule.get("overrides") is not None:
            pos = next(i for i, r in enumerate(order) if r["no"] == rule["overrides"])
            order.insert(pos, rule)

    decider = None
    outcome = world["default"]
    for rule in order:
        when, then = _in_force(rule, case_date)
        if all(_holds(atom, record, case_date) for atom in when):
            decider, outcome = rule["no"], then
            break

    out: dict = {"result": outcome}
    if world.get("ask_rule") is not None:
        out["decider"] = decider == world["ask_rule"]
    return out
