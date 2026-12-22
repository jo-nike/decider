"""Independent solver for the `quantifiers` family, written from specs/families/quantifiers.md only."""

from __future__ import annotations

_CMP = {
    "gt": lambda v, t: v > t,
    "ge": lambda v, t: v >= t,
    "lt": lambda v, t: v < t,
    "le": lambda v, t: v <= t,
}


def _holds(quant: str, c: int, n: int, k: int | None) -> bool:
    if quant == "all":
        return c == n
    if quant == "any":
        return c >= 1
    if quant == "none":
        return c == 0
    if quant == "not_all":
        return c < n
    if k is None:
        raise ValueError(f"quant {quant!r} needs k")
    if quant == "at_least":
        return c >= k
    if quant == "more_than":
        return c > k
    if quant == "at_most":
        return c <= k
    if quant == "fewer_than":
        return c < k
    if quant == "exactly":
        return c == k
    raise ValueError(f"unknown quant {quant!r}")


def solve(world: dict) -> dict:
    items = world["items"]
    threshold = world["threshold"]
    test = _CMP[world["cmp"]]
    c = sum(1 for item in items if test(item["value"], threshold))
    out: dict = {"rule": _holds(world["quant"], c, len(items), world["k"])}
    if world["ask_count"]:
        matches = [oid for oid, count in world["count_options"].items() if count == c]
        assert len(matches) == 1, f"expected exactly one option for count {c}, got {matches}"
        out["count"] = matches[0]
    return out
