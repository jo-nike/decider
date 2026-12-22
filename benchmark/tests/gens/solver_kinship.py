"""Independent solver for the `kinship` family, written from specs/families/kinship.md only."""

from __future__ import annotations


def _rel(x: str, y: str, couples: list[list[str]], parents: dict[str, list[str]]) -> str:
    def par(p: str) -> list[str]:
        return list(parents.get(p, []))

    def sibling(a: str, b: str) -> bool:
        return a != b and a in parents and b in parents and set(parents[a]) == set(parents[b])

    if any({x, y} == set(couple) for couple in couples):
        return "spouse"
    if x in par(y):
        return "parent"
    if y in par(x):
        return "child"
    if sibling(x, y):
        return "sibling"
    if any(x in par(p) for p in par(y)):
        return "grandparent"
    if any(y in par(p) for p in par(x)):
        return "grandchild"
    if any(sibling(x, p) for p in par(y)):
        return "aunt_or_uncle"
    if any(sibling(y, p) for p in par(x)):
        return "niece_or_nephew"
    if any(sibling(px, py) for px in par(x) for py in par(y)):
        return "cousin"
    return "none_of_these"


def solve(world: dict) -> dict:
    x, y = world["pair"]
    rel = _rel(x, y, world["couples"], world["parents"])
    out: dict = {}
    for qid in world["ask"]:
        if qid == "rel":
            out["rel"] = rel
        elif qid == "claim":
            out["claim"] = rel == world["claimed"]
        else:
            raise ValueError(f"unknown question {qid!r}")
    return out
