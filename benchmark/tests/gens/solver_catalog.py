"""Independent solver for the `catalog` family, written from specs/families/catalog.md only."""

from __future__ import annotations

QUESTION_IDS = {
    "station": ("depot", "station"),
    "sku": ("sku", "item"),
    "tariff": ("line", "rate"),
}


def _in_band(value: int, band: list[int], rule: str) -> bool:
    lo, hi = band
    if rule == "upper_exclusive":
        return lo <= value < hi
    if rule == "lower_exclusive":
        return lo < value <= hi
    raise ValueError(f"unknown band rule {rule!r}")


def solve(world: dict) -> dict:
    attrs = world["attrs"]
    query = world["query"]
    band_spec = world["band"]

    matches = []
    for entry in world["catalog"]:
        if any(entry["attrs"][a] != query["attrs"][a] for a in attrs):
            continue
        if entry["band"] is not None and not _in_band(query["value"], entry["band"], band_spec["rule"]):
            continue
        matches.append(entry["id"])

    if len(matches) != 1:
        raise ValueError(f"expected exactly one matching entry, got {matches}")

    even, odd = QUESTION_IDS[world["kind"]]
    qid = even if world["surface"]["seed"] % 2 == 0 else odd
    return {qid: matches[0]}
