"""Independent solver for the `sql_query` family, written from specs/families/sql_query.md only."""

from __future__ import annotations

_CMP = {
    "=": lambda v, t: v == t,
    "!=": lambda v, t: v != t,
    ">": lambda v, t: v > t,
    ">=": lambda v, t: v >= t,
    "<": lambda v, t: v < t,
    "<=": lambda v, t: v <= t,
}

_OP = {
    "and": lambda a, b: a and b,
    "or": lambda a, b: a or b,
}


def _cond(row: dict, cond: dict) -> bool:
    value = row[cond["col"]]
    if value is None or cond["value"] is None:
        return False
    return _CMP[cond["cmp"]](value, cond["value"])


def _where(row: dict, where: dict) -> bool:
    truths = [_cond(row, cond) for cond in where["conds"]]
    ops = where["ops"]
    if len(truths) == 1:
        return truths[0]
    if len(truths) == 2:
        return _OP[ops[0]](truths[0], truths[1])
    c0, c1, c2 = truths
    group = where.get("group")
    if group is not None:
        group = list(group)
    if group == [0, 1]:
        return _OP[ops[1]](_OP[ops[0]](c0, c1), c2)
    if group == [1, 2]:
        return _OP[ops[0]](c0, _OP[ops[1]](c1, c2))
    if group is not None:
        raise ValueError(f"unknown group {group!r}")
    # AND binds tighter than OR.
    if ops[0] == "or" and ops[1] == "and":
        return c0 or (c1 and c2)
    return _OP[ops[1]](_OP[ops[0]](c0, c1), c2)


def _value(world: dict):
    matching = [row for row in world["rows"] if _where(row, world["where"])]
    kind = world["kind"]
    if kind == "count_star":
        return len(matching)
    agg_col = world["agg_col"]
    if kind == "count_col":
        return sum(1 for row in matching if row[agg_col] is not None)
    if kind in ("sum", "max", "min"):
        values = [row[agg_col] for row in matching if row[agg_col] is not None]
        return {"sum": sum, "max": max, "min": min}[kind](values)
    if kind == "group_top":
        # The spec says only "total = sum of agg_col". A group with no non-null
        # value is given a NULL total here, ranked below every number (SQL SUM).
        totals: dict = {}
        for row in matching:
            name = row[world["group_col"]]
            totals.setdefault(name, None)
            if row[agg_col] is not None:
                totals[name] = (totals[name] or 0) + row[agg_col]
        return min(
            totals,
            key=lambda name: (totals[name] is None, -(totals[name] or 0), name),
        )
    raise ValueError(f"unknown kind {kind!r}")


def solve(world: dict) -> dict:
    value = _value(world)
    out: dict = {}
    if "result" in world["ask"]:
        matches = [
            oid for oid, option in world["options"].items() if type(option) is type(value) and option == value
        ]
        assert len(matches) == 1, f"expected exactly one option for {value!r}, got {matches}"
        out["result"] = matches[0]
    if "check" in world["ask"]:
        if world["kind"] == "group_top":
            out["check"] = value == world["check"]
        else:
            out["check"] = value >= world["check"]
    return out
