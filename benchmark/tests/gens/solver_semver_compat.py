"""Independent solver for the `semver_compat` family, written from specs/families/semver_compat.md only."""

from __future__ import annotations


def _parse(text: str) -> tuple[int, int, int]:
    major, minor, patch = (int(part) for part in text.split("."))
    return (major, minor, patch)


def _satisfies(v: tuple[int, int, int], op: str, b: tuple[int, int, int]) -> bool:
    if op == ">=":
        return v >= b
    if op == ">":
        return v > b
    if op == "<":
        return v < b
    if op == "<=":
        return v <= b
    if op == "^":
        return b <= v < (b[0] + 1, 0, 0)
    if op == "~":
        return b <= v < (b[0], b[1] + 1, 0)
    raise ValueError(f"unknown op {op!r}")


def solve(world: dict) -> dict:
    constraints = [(c["op"], _parse(c["version"])) for c in world["constraints"]]

    def good(text: str) -> bool:
        v = _parse(text)
        return all(_satisfies(v, op, b) for op, b in constraints)

    out: dict = {}
    if "ok" in world["ask"]:
        out["ok"] = good(world["probe"])
    if "pick" in world["ask"]:
        goods = [c for c in world["candidates"] if good(c)]
        target = max(goods, key=_parse) if goods else None
        matches = [oid for oid, value in world["pick_options"].items() if value == target]
        assert len(matches) == 1, f"expected exactly one option for {target!r}, got {matches}"
        out["pick"] = matches[0]
    return out
