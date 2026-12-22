"""Independent solver for the `bom_build` family, written from specs/families/bom_build.md only."""

from __future__ import annotations


def solve(world: dict) -> dict:
    covered: dict[str, int] = {}
    for part in world["parts"]:
        available = part["packs"] * part["pack_size"] - part["reserved"]
        assert available >= 0, f"negative availability for {part['id']}"
        covered[part["id"]] = available // part["per_unit"]
    units = min(covered.values())
    limiting = [pid for pid, n in covered.items() if n == units]
    assert len(limiting) == 1, f"expected a single limiting part, got {limiting}"
    out: dict = {}
    if "units" in world["ask"]:
        matches = [oid for oid, n in world["unit_options"].items() if n == units]
        assert len(matches) == 1, f"expected exactly one option for {units}, got {matches}"
        out["units"] = matches[0]
    if "limit" in world["ask"]:
        out["limit"] = limiting[0]
    if "enough" in world["ask"]:
        out["enough"] = units >= world["wanted"]
    return out
